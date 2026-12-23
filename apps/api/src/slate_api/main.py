from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from slate_analytics import (
    ColumnCatalogEntry,
    DatasetCatalogSnapshot,
    InMemoryResultCache,
    LocalDatasetResolver,
    SlateAnalyticsError,
    execute_plan,
)
from slate_api.ai.gemini import GeminiProvider
from slate_api.ai.provider import PromptLoader
from slate_api.config import settings
from slate_api.db.store import MetadataStore
from slate_api.discovery.service import run_automatic_first_analysis, understand_dataset
from slate_api.ingestion.parser import ingest_file_to_parquet
from slate_api.insight.service import generate_insight_card
from slate_api.knowledge.profiler import profile_parquet_with_polars
from slate_api.planner.service import plan_question

app = FastAPI(title="SLATE API", version="0.1.0")


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={"detail": f"Server error: {type(exc).__name__}: {exc}"},
    )
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins + ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

store = MetadataStore(settings.database_url)
resolver = LocalDatasetResolver(settings.parquet_dir)
result_cache = InMemoryResultCache()
ai_provider = GeminiProvider(api_key=settings.gemini_api_key, model_name=settings.gemini_model)
prompt_loader = PromptLoader(settings.prompts_dir)


def _register_catalog(version: dict[str, Any]) -> DatasetCatalogSnapshot:
    snap = DatasetCatalogSnapshot(
        dataset_id=version["dataset_id"],
        dataset_version_id=version["dataset_version_id"],
        parquet_uri=version["parquet_uri"],
        ingest_checksum=version["ingest_checksum"],
        columns=[
            ColumnCatalogEntry(name=c["name"], logical_type=c["logical_type"])
            for c in version["columns"]
        ],
    )
    resolver.register(snap)
    return snap


# --- Request models ---
class RenameDatasetRequest(BaseModel):
    name: str


class ConfirmSchemaRequest(BaseModel):
    sheet_name: str | None = None
    type_overrides: dict[str, str] = {}
    run_discovery: bool = True


class UpdateKnowledgeRequest(BaseModel):
    knowledge: dict[str, Any]
    rerun_discovery: bool = True


class AskQuestionRequest(BaseModel):
    session_id: str | None = None
    dataset_version_id: str
    question: str


class CreateSessionRequest(BaseModel):
    dataset_id: str
    dataset_version_id: str
    title: str = "New Investigation"


class DiscoverRequest(BaseModel):
    session_id: str | None = None
    dataset_version_id: str
    force_refresh: bool = False
    primary_outcome: str | None = None


# --- Health & Config ---
@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "engine": "duckdb",
        "ai_configured": ai_provider.is_configured(),
        "ai_model": ai_provider.model_name,
        "database": "sqlite" if settings.database_url.startswith("sqlite") else "postgresql",
    }


# --- Datasets & Upload ---
@app.get("/api/datasets")
def list_datasets() -> list[dict[str, Any]]:
    return store.list_datasets()


@app.get("/api/datasets/{dataset_id}")
def get_dataset(dataset_id: str) -> dict[str, Any]:
    ds = store.get_dataset(dataset_id)
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    ver = store.get_version(ds["active_version_id"])
    return {**ds, "active_version": ver}


@app.patch("/api/datasets/{dataset_id}")
def rename_dataset(dataset_id: str, req: RenameDatasetRequest) -> dict[str, Any]:
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Dataset name cannot be empty.")
    updated = store.rename_dataset(dataset_id, name)
    if not updated:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return updated


@app.delete("/api/datasets/{dataset_id}")
def delete_dataset(dataset_id: str) -> dict[str, Any]:
    ok = store.delete_dataset(dataset_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return {"deleted": True, "dataset_id": dataset_id}


@app.post("/api/datasets/{dataset_id}/open")
def open_dataset_session(dataset_id: str) -> dict[str, Any]:
    ds = store.get_dataset(dataset_id)
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    sessions = [s for s in store.list_sessions() if s["dataset_id"] == dataset_id]
    if sessions:
        sid = sessions[0]["session_id"]
    else:
        sid = f"sess_{uuid.uuid4().hex[:10]}"
        store.save_session(sid, dataset_id, ds["active_version_id"], ds["name"])
    return get_session_workspace(sid)


@app.post("/api/upload")
async def upload_dataset(
    file: UploadFile = File(...),
    sheet_name: str | None = Form(None),
    question: str | None = Form(None),
) -> dict[str, Any]:
    filename = file.filename or "upload.csv"
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext not in ("csv", "xlsx", "xlsm", "xls"):
        raise HTTPException(
            status_code=400,
            detail="Unsupported file format. Please upload a CSV or Excel (.xlsx) file.",
        )

    dataset_id = f"ds_{uuid.uuid4().hex[:10]}"
    version_id = f"v_{uuid.uuid4().hex[:10]}"
    raw_path = settings.uploads_dir / f"{dataset_id}_{version_id}.{ext}"
    parquet_path = settings.parquet_dir / f"{dataset_id}_{version_id}.parquet"

    with raw_path.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    try:
        ingest_info = ingest_file_to_parquet(
            raw_path=raw_path,
            parquet_path=parquet_path,
            file_format=ext,
            sheet_name=sheet_name,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not read the uploaded file: {exc}",
        ) from exc

    profile = profile_parquet_with_polars(
        parquet_path=ingest_info["parquet_uri"],
        columns_meta=ingest_info["columns"],
    )

    version_data = {
        "dataset_version_id": version_id,
        "dataset_id": dataset_id,
        "version_number": 1,
        "raw_uri": str(raw_path),
        "parquet_uri": ingest_info["parquet_uri"],
        "sheet_name": ingest_info["sheet_name"],
        "available_sheets": ingest_info["available_sheets"],
        "ingest_checksum": ingest_info["ingest_checksum"],
        "row_count": ingest_info["row_count"],
        "columns": ingest_info["columns"],
        "changes": ingest_info["changes"],
        "profile": profile,
        "knowledge": None,
        "confirmed": False,
    }
    store.save_dataset(
        dataset_id=dataset_id,
        name=Path(filename).stem,
        original_filename=filename,
        file_format=ext,
        version_id=version_id,
    )
    store.save_version(version_data)

    # Create persistent investigation session
    session_id = f"sess_{uuid.uuid4().hex[:10]}"
    store.save_session(
        session_id=session_id,
        dataset_id=dataset_id,
        dataset_version_id=version_id,
        title=Path(filename).stem,
    )
    store.add_timeline_event(
        event_id=f"ev_{uuid.uuid4().hex[:10]}",
        session_id=session_id,
        event_type="upload",
        title=f"Uploaded {filename}",
        summary=f"{ingest_info['row_count']} rows, {len(ingest_info['columns'])} columns.",
        payload={"changes": ingest_info["changes"]},
    )

    return {
        "dataset_id": dataset_id,
        "dataset_version_id": version_id,
        "session_id": session_id,
        "filename": filename,
        "row_count": ingest_info["row_count"],
        "columns": ingest_info["columns"],
        "changes": ingest_info["changes"],
        "available_sheets": ingest_info["available_sheets"],
        "sheet_name": ingest_info["sheet_name"],
        "profile": profile,
        "initial_question": question,
    }


@app.post("/api/datasets/versions/{version_id}/confirm")
def confirm_dataset_version(version_id: str, req: ConfirmSchemaRequest) -> dict[str, Any]:
    """Apply user sheet selection / column type overrides, re-ingest if needed, and optionally run automatic first analysis."""
    ver = store.get_version(version_id)
    if not ver:
        raise HTTPException(status_code=404, detail="Dataset version not found.")

    raw_path = Path(ver["raw_uri"])
    ext = raw_path.suffix.lower().lstrip(".")
    need_reingest = bool(req.type_overrides) or (
        req.sheet_name is not None and req.sheet_name != ver.get("sheet_name")
    )

    if need_reingest:
        new_version_id = f"v_{uuid.uuid4().hex[:10]}"
        parquet_path = settings.parquet_dir / f"{ver['dataset_id']}_{new_version_id}.parquet"
        ingest_info = ingest_file_to_parquet(
            raw_path=raw_path,
            parquet_path=parquet_path,
            file_format=ext,
            sheet_name=req.sheet_name or ver.get("sheet_name"),
            type_overrides=req.type_overrides,
        )
        profile = profile_parquet_with_polars(ingest_info["parquet_uri"], ingest_info["columns"])
        ver = {
            **ver,
            "dataset_version_id": new_version_id,
            "version_number": ver["version_number"] + 1,
            "parquet_uri": ingest_info["parquet_uri"],
            "sheet_name": ingest_info["sheet_name"],
            "available_sheets": ingest_info["available_sheets"],
            "ingest_checksum": ingest_info["ingest_checksum"],
            "row_count": ingest_info["row_count"],
            "columns": ingest_info["columns"],
            "changes": ingest_info["changes"],
            "profile": profile,
            "knowledge": None,
            "confirmed": True,
        }
        store.save_dataset(
            dataset_id=ver["dataset_id"],
            name=Path(ver["raw_uri"]).stem,
            original_filename=Path(ver["raw_uri"]).name,
            file_format=ext,
            version_id=new_version_id,
        )
        store.save_version(ver)
    else:
        ver["confirmed"] = True
        store.save_version(ver)

    return {
        "dataset_version_id": ver["dataset_version_id"],
        "dataset_id": ver["dataset_id"],
        "columns": ver["columns"],
        "changes": ver["changes"],
        "profile": ver["profile"],
        "sheet_name": ver["sheet_name"],
        "available_sheets": ver["available_sheets"],
        "confirmed": True,
    }


@app.post("/api/discover")
def discover(req: DiscoverRequest) -> dict[str, Any]:
    """Run the 6-stage Automatic First Analysis (cached knowledge reused unless force_refresh=True)."""
    ver = store.get_version(req.dataset_version_id)
    if not ver:
        raise HTTPException(status_code=404, detail="Dataset version not found.")

    snap = _register_catalog(ver)
    profile = ver["profile"] or profile_parquet_with_polars(ver["parquet_uri"], ver["columns"])
    existing_knowledge = None if req.force_refresh else ver.get("knowledge")

    discovery = run_automatic_first_analysis(
        profile=profile,
        existing_knowledge=existing_knowledge,
        catalog=snap,
        resolver=resolver,
        cache=result_cache,
        ai=ai_provider,
        prompts=prompt_loader,
        primary_outcome_override=req.primary_outcome,
    )

    store.update_version_knowledge(ver["dataset_version_id"], discovery["knowledge"])
    for res in discovery["verified_results"]:
        store.save_verified_result(res.model_dump(mode="json", by_alias=True))

    if req.session_id:
        for card in discovery["cards"]:
            store.add_card(req.session_id, card)
        store.add_timeline_event(
            event_id=f"ev_{uuid.uuid4().hex[:10]}",
            session_id=req.session_id,
            event_type="discovery",
            title=f"Automatic Analysis ({len(discovery['cards'])} findings)",
            summary=discovery["overall_summary"],
            payload={"probes_run": discovery["probes_run"]},
        )

    return {
        "dataset_version_id": ver["dataset_version_id"],
        "knowledge": discovery["knowledge"],
        "overall_summary": discovery["overall_summary"],
        "probes_run": discovery["probes_run"],
        "cards": discovery["cards"],
        "suggested_questions": discovery.get("suggested_questions", []),
    }


@app.put("/api/datasets/versions/{version_id}/knowledge")
def update_knowledge(version_id: str, req: UpdateKnowledgeRequest) -> dict[str, Any]:
    """Allow the user to edit/correct dataset column meanings and summability."""
    ver = store.get_version(version_id)
    if not ver:
        raise HTTPException(status_code=404, detail="Dataset version not found.")
    store.update_version_knowledge(version_id, req.knowledge)
    return {"dataset_version_id": version_id, "knowledge": req.knowledge}


# --- Question -> Plan -> Validate -> Execute -> Insight ---
@app.post("/api/ask")
def ask_question(req: AskQuestionRequest) -> dict[str, Any]:
    ver = store.get_version(req.dataset_version_id)
    if not ver:
        raise HTTPException(status_code=404, detail="Dataset version not found.")

    snap = _register_catalog(ver)
    session_id = req.session_id
    if not session_id:
        session_id = f"sess_{uuid.uuid4().hex[:10]}"
        store.save_session(session_id, ver["dataset_id"], ver["dataset_version_id"], req.question[:60])

    # Layer session context cleanly (short summaries + table columns/top rows, never full raw dataset)
    prior_cards = store.list_cards(session_id)
    session_context = [
        {
            "title": c.get("title", ""),
            "question": c.get("question", ""),
            "key_finding": c.get("key_finding", ""),
            "steps": (c.get("working") or {}).get("steps", []),
            "sample_result_rows": ((c.get("table") or {}).get("rows") or [])[:3],
        }
        for c in prior_cards[-4:]
    ]

    store.add_timeline_event(
        event_id=f"ev_{uuid.uuid4().hex[:10]}",
        session_id=session_id,
        event_type="question",
        title="Question asked",
        summary=req.question,
    )

    plan_outcome = plan_question(
        question=req.question,
        dataset_id=ver["dataset_id"],
        dataset_version_id=ver["dataset_version_id"],
        columns=ver["columns"],
        knowledge=ver.get("knowledge"),
        session_context=session_context,
        resolver=resolver,
        ai=ai_provider,
        prompts=prompt_loader,
    )

    if plan_outcome["status"] != "valid":
        store.add_timeline_event(
            event_id=f"ev_{uuid.uuid4().hex[:10]}",
            session_id=session_id,
            event_type="error",
            title="Could not answer question",
            summary=plan_outcome.get("reason", "Unknown error"),
            payload=plan_outcome,
        )
        return {
            "status": plan_outcome["status"],
            "session_id": session_id,
            "reason": plan_outcome.get("reason"),
            "suggested_question": plan_outcome.get("suggested_question"),
            "errors": plan_outcome.get("errors", []),
            "attempts": plan_outcome.get("attempts", 1),
        }

    plan = plan_outcome["plan"]
    try:
        exec_resp = execute_plan(plan, resolver, cache=result_cache)
    except SlateAnalyticsError as exc:
        store.add_timeline_event(
            event_id=f"ev_{uuid.uuid4().hex[:10]}",
            session_id=session_id,
            event_type="error",
            title="Execution error",
            summary=exc.user_message,
        )
        return {
            "status": "execution_error",
            "session_id": session_id,
            "reason": exc.user_message,
            "suggested_question": "Try narrowing your question or checking column names.",
        }

    for r in exec_resp.results:
        store.save_verified_result(r.model_dump(mode="json", by_alias=True))

    card = generate_insight_card(
        question=req.question,
        plan=plan,
        results=exec_resp.results,
        ai=ai_provider,
        prompts=prompt_loader,
    )
    store.add_card(session_id, card)
    store.add_timeline_event(
        event_id=f"ev_{uuid.uuid4().hex[:10]}",
        session_id=session_id,
        event_type="insight",
        title=card["title"],
        summary=card["key_finding"],
        payload={"card_id": card["card_id"], "result_ids": card["result_ids"], "plan_attempts": plan_outcome["attempts"]},
    )

    return {
        "status": "ok",
        "session_id": session_id,
        "card": card,
        "plan_attempts": plan_outcome["attempts"],
        "cache_hits": exec_resp.cache_hits,
    }


# --- Sessions / Canvas / Timeline / Provenance ---
@app.get("/api/sessions")
def list_sessions() -> list[dict[str, Any]]:
    return store.list_sessions()


@app.post("/api/sessions")
def create_session(req: CreateSessionRequest) -> dict[str, Any]:
    sid = f"sess_{uuid.uuid4().hex[:10]}"
    store.save_session(sid, req.dataset_id, req.dataset_version_id, req.title)
    return {"session_id": sid, "dataset_id": req.dataset_id, "dataset_version_id": req.dataset_version_id, "title": req.title}


@app.get("/api/sessions/{session_id}")
def get_session_workspace(session_id: str) -> dict[str, Any]:
    sess = store.get_session(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found.")
    ver = store.get_version(sess["dataset_version_id"])
    cards = store.list_cards(session_id)
    timeline = store.list_timeline(session_id)
    return {
        "session": sess,
        "dataset_version": ver,
        "cards": cards,
        "timeline": timeline,
    }


@app.get("/api/results/{result_id}")
def get_verified_result(result_id: str) -> dict[str, Any]:
    res = store.get_verified_result(result_id)
    if not res:
        raise HTTPException(status_code=404, detail="VerifiedResult not found.")
    return res
