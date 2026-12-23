from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class DatasetRow(Base):
    __tablename__ = "datasets"
    dataset_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    original_filename: Mapped[str] = mapped_column(String(255))
    file_format: Mapped[str] = mapped_column(String(32))
    active_version_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class DatasetVersionRow(Base):
    __tablename__ = "dataset_versions"
    dataset_version_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(String(64), index=True)
    version_number: Mapped[int] = mapped_column(Integer, default=1)
    raw_uri: Mapped[str] = mapped_column(Text)
    parquet_uri: Mapped[str] = mapped_column(Text)
    sheet_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    available_sheets_json: Mapped[str] = mapped_column(Text, default="[]")
    ingest_checksum: Mapped[str] = mapped_column(String(64))
    row_count: Mapped[int] = mapped_column(Integer)
    columns_json: Mapped[str] = mapped_column(Text)
    changes_json: Mapped[str] = mapped_column(Text, default="[]")
    profile_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    knowledge_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    confirmed: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class AnalysisSessionRow(Base):
    __tablename__ = "sessions"
    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(String(64), index=True)
    dataset_version_id: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


class AnalysisCardRow(Base):
    __tablename__ = "analysis_cards"
    card_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    card_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class TimelineEventRow(Base):
    __tablename__ = "timeline_events"
    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    event_type: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(255))
    summary: Mapped[str] = mapped_column(Text, default="")
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class VerifiedResultRow(Base):
    __tablename__ = "verified_results"
    result_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(64), index=True)
    dataset_version_id: Mapped[str] = mapped_column(String(64), index=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    result_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class MetadataStore:
    def __init__(self, database_url: str) -> None:
        if database_url.startswith("sqlite:///"):
            db_path = Path(database_url.removeprefix("sqlite:///"))
            db_path.parent.mkdir(parents=True, exist_ok=True)
            connect_args = {"check_same_thread": False}
        else:
            connect_args = {}
        self.engine = create_engine(database_url, connect_args=connect_args, future=True)
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine, future=True)

    def session(self) -> Session:
        return self.SessionLocal()

    # Datasets & versions
    def save_dataset(
        self,
        dataset_id: str,
        name: str,
        original_filename: str,
        file_format: str,
        version_id: str,
    ) -> None:
        with self.session() as db:
            existing = db.get(DatasetRow, dataset_id)
            if existing:
                existing.active_version_id = version_id
            else:
                db.add(
                    DatasetRow(
                        dataset_id=dataset_id,
                        name=name,
                        original_filename=original_filename,
                        file_format=file_format,
                        active_version_id=version_id,
                    )
                )
            db.commit()

    def save_version(self, data: dict[str, Any]) -> None:
        with self.session() as db:
            row = DatasetVersionRow(
                dataset_version_id=data["dataset_version_id"],
                dataset_id=data["dataset_id"],
                version_number=data.get("version_number", 1),
                raw_uri=data["raw_uri"],
                parquet_uri=data["parquet_uri"],
                sheet_name=data.get("sheet_name"),
                available_sheets_json=json.dumps(data.get("available_sheets", [])),
                ingest_checksum=data["ingest_checksum"],
                row_count=data["row_count"],
                columns_json=json.dumps(data["columns"]),
                changes_json=json.dumps(data.get("changes", [])),
                profile_json=json.dumps(data["profile"]) if data.get("profile") is not None else None,
                knowledge_json=json.dumps(data["knowledge"]) if data.get("knowledge") is not None else None,
                confirmed=1 if data.get("confirmed") else 0,
            )
            db.merge(row)
            db.commit()

    def get_dataset(self, dataset_id: str) -> dict[str, Any] | None:
        with self.session() as db:
            ds = db.get(DatasetRow, dataset_id)
            if not ds:
                return None
            return {
                "dataset_id": ds.dataset_id,
                "name": ds.name,
                "original_filename": ds.original_filename,
                "file_format": ds.file_format,
                "active_version_id": ds.active_version_id,
                "created_at": ds.created_at.isoformat(),
            }

    def list_datasets(self) -> list[dict[str, Any]]:
        with self.session() as db:
            rows = db.scalars(select(DatasetRow).order_by(DatasetRow.created_at.desc())).all()
            out = []
            for ds in rows:
                ver = self.get_version(ds.active_version_id)
                latest_sess = db.scalars(
                    select(AnalysisSessionRow)
                    .where(AnalysisSessionRow.dataset_id == ds.dataset_id)
                    .order_by(AnalysisSessionRow.updated_at.desc())
                ).first()
                out.append(
                    {
                        "dataset_id": ds.dataset_id,
                        "name": ds.name,
                        "original_filename": ds.original_filename,
                        "file_format": ds.file_format,
                        "active_version_id": ds.active_version_id,
                        "latest_session_id": latest_sess.session_id if latest_sess else None,
                        "row_count": ver["row_count"] if ver else 0,
                        "column_count": len(ver["columns"]) if ver else 0,
                        "created_at": ds.created_at.isoformat(),
                    }
                )
            return out

    def rename_dataset(self, dataset_id: str, new_name: str) -> dict[str, Any] | None:
        with self.session() as db:
            ds = db.get(DatasetRow, dataset_id)
            if not ds:
                return None
            ds.name = new_name
            db.commit()
            return self.get_dataset(dataset_id)

    def delete_dataset(self, dataset_id: str) -> bool:
        with self.session() as db:
            ds = db.get(DatasetRow, dataset_id)
            if not ds:
                return False
            sess_rows = db.scalars(
                select(AnalysisSessionRow).where(AnalysisSessionRow.dataset_id == dataset_id)
            ).all()
            for s in sess_rows:
                for c in db.scalars(select(AnalysisCardRow).where(AnalysisCardRow.session_id == s.session_id)).all():
                    db.delete(c)
                for ev in db.scalars(select(TimelineEventRow).where(TimelineEventRow.session_id == s.session_id)).all():
                    db.delete(ev)
                db.delete(s)
            for v in db.scalars(select(DatasetVersionRow).where(DatasetVersionRow.dataset_id == dataset_id)).all():
                for vr in db.scalars(select(VerifiedResultRow).where(VerifiedResultRow.dataset_version_id == v.dataset_version_id)).all():
                    db.delete(vr)
                db.delete(v)
            db.delete(ds)
            db.commit()
            return True

    def get_version(self, dataset_version_id: str) -> dict[str, Any] | None:
        with self.session() as db:
            v = db.get(DatasetVersionRow, dataset_version_id)
            if not v:
                return None
            return {
                "dataset_version_id": v.dataset_version_id,
                "dataset_id": v.dataset_id,
                "version_number": v.version_number,
                "raw_uri": v.raw_uri,
                "parquet_uri": v.parquet_uri,
                "sheet_name": v.sheet_name,
                "available_sheets": json.loads(v.available_sheets_json or "[]"),
                "ingest_checksum": v.ingest_checksum,
                "row_count": v.row_count,
                "columns": json.loads(v.columns_json),
                "changes": json.loads(v.changes_json or "[]"),
                "profile": json.loads(v.profile_json) if v.profile_json else None,
                "knowledge": json.loads(v.knowledge_json) if v.knowledge_json else None,
                "confirmed": bool(v.confirmed),
                "created_at": v.created_at.isoformat(),
            }

    def update_version_knowledge(self, dataset_version_id: str, knowledge: dict[str, Any]) -> None:
        with self.session() as db:
            v = db.get(DatasetVersionRow, dataset_version_id)
            if v:
                v.knowledge_json = json.dumps(knowledge)
                db.commit()

    def update_version_profile(self, dataset_version_id: str, profile: dict[str, Any]) -> None:
        with self.session() as db:
            v = db.get(DatasetVersionRow, dataset_version_id)
            if v:
                v.profile_json = json.dumps(profile)
                db.commit()

    # Sessions
    def save_session(self, session_id: str, dataset_id: str, dataset_version_id: str, title: str) -> None:
        with self.session() as db:
            existing = db.get(AnalysisSessionRow, session_id)
            if existing:
                existing.title = title
                existing.dataset_version_id = dataset_version_id
                existing.updated_at = _utcnow()
            else:
                db.add(
                    AnalysisSessionRow(
                        session_id=session_id,
                        dataset_id=dataset_id,
                        dataset_version_id=dataset_version_id,
                        title=title,
                    )
                )
            db.commit()

    def list_sessions(self) -> list[dict[str, Any]]:
        with self.session() as db:
            rows = db.scalars(select(AnalysisSessionRow).order_by(AnalysisSessionRow.updated_at.desc())).all()
            return [
                {
                    "session_id": r.session_id,
                    "dataset_id": r.dataset_id,
                    "dataset_version_id": r.dataset_version_id,
                    "title": r.title,
                    "created_at": r.created_at.isoformat(),
                    "updated_at": r.updated_at.isoformat(),
                }
                for r in rows
            ]

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self.session() as db:
            r = db.get(AnalysisSessionRow, session_id)
            if not r:
                return None
            return {
                "session_id": r.session_id,
                "dataset_id": r.dataset_id,
                "dataset_version_id": r.dataset_version_id,
                "title": r.title,
                "created_at": r.created_at.isoformat(),
                "updated_at": r.updated_at.isoformat(),
            }

    # Cards
    def add_card(self, session_id: str, card: dict[str, Any]) -> None:
        with self.session() as db:
            existing = db.scalars(select(AnalysisCardRow).where(AnalysisCardRow.session_id == session_id)).all()
            db.add(
                AnalysisCardRow(
                    card_id=card["card_id"],
                    session_id=session_id,
                    sort_order=len(existing),
                    card_json=json.dumps(card),
                )
            )
            sess = db.get(AnalysisSessionRow, session_id)
            if sess:
                sess.updated_at = _utcnow()
            db.commit()

    def list_cards(self, session_id: str) -> list[dict[str, Any]]:
        with self.session() as db:
            rows = db.scalars(
                select(AnalysisCardRow)
                .where(AnalysisCardRow.session_id == session_id)
                .order_by(AnalysisCardRow.sort_order.asc(), AnalysisCardRow.created_at.asc())
            ).all()
            return [json.loads(r.card_json) for r in rows]

    # Timeline
    def add_timeline_event(
        self,
        event_id: str,
        session_id: str,
        event_type: str,
        title: str,
        summary: str = "",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self.session() as db:
            row = TimelineEventRow(
                event_id=event_id,
                session_id=session_id,
                event_type=event_type,
                title=title,
                summary=summary,
                payload_json=json.dumps(payload or {}),
            )
            db.add(row)
            db.commit()
            return {
                "event_id": row.event_id,
                "session_id": row.session_id,
                "event_type": row.event_type,
                "title": row.title,
                "summary": row.summary,
                "payload": payload or {},
                "created_at": row.created_at.isoformat(),
            }

    def list_timeline(self, session_id: str) -> list[dict[str, Any]]:
        with self.session() as db:
            rows = db.scalars(
                select(TimelineEventRow)
                .where(TimelineEventRow.session_id == session_id)
                .order_by(TimelineEventRow.created_at.asc())
            ).all()
            return [
                {
                    "event_id": r.event_id,
                    "session_id": r.session_id,
                    "event_type": r.event_type,
                    "title": r.title,
                    "summary": r.summary,
                    "payload": json.loads(r.payload_json or "{}"),
                    "created_at": r.created_at.isoformat(),
                }
                for r in rows
            ]

    # Verified results
    def save_verified_result(self, result_dict: dict[str, Any]) -> None:
        with self.session() as db:
            db.merge(
                VerifiedResultRow(
                    result_id=result_dict["result_id"],
                    plan_id=result_dict["plan_id"],
                    dataset_version_id=result_dict["dataset_version_id"],
                    content_hash=result_dict["content_hash"],
                    result_json=json.dumps(result_dict),
                )
            )
            db.commit()

    def get_verified_result(self, result_id: str) -> dict[str, Any] | None:
        with self.session() as db:
            r = db.get(VerifiedResultRow, result_id)
            return json.loads(r.result_json) if r else None
