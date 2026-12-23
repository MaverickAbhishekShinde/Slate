from __future__ import annotations

import json
import re
import uuid
from typing import Any

from slate_analytics import (
    DatasetCatalogSnapshot,
    ExecutionPlan,
    ExecutionStep,
    LocalDatasetResolver,
    OutputDecl,
    execute_plan,
    validate_plan,
)
from slate_analytics.discovery import (
    ProbeSpec,
    build_controlled_probe,
    build_discovery_probes,
    score_verified_result,
)
from slate_analytics.models.plan import DatasetInputRef, StepInputRef
from slate_analytics.models.result import VerifiedResult
from slate_analytics.ports.cache import ResultCache
from slate_api.ai.provider import AIProvider, PromptLoader
from slate_api.insight.service import build_vegalite_spec, build_working_explanation
from slate_api.knowledge.verifier import verify_proposed_formulas

CAUSAL_CLAIM_RE = re.compile(
    r"\b(causes|caused by|due to|leads to|drives|driven by|results in|because of)\b",
    re.IGNORECASE,
)


def understand_dataset(
    profile: dict[str, Any],
    ai: AIProvider,
    prompts: PromptLoader,
) -> dict[str, Any]:
    """Step 2 of Automatic First Analysis: ONE AI call using masked samples & profile only."""
    safe_cols = [
        {
            "name": c["name"],
            "logical_type": c["logical_type"],
            "null_rate": c["null_rate"],
            "distinct_count": c["distinct_count"],
            "min": c.get("min"),
            "max": c.get("max"),
            "mean": c.get("mean"),
            "is_pii": c.get("is_pii", False),
            "sample_values": c.get("masked_samples", []),
        }
        for c in profile.get("columns", [])
    ]
    payload = {
        "row_count": profile["row_count"],
        "column_count": profile["column_count"],
        "duplicate_rows": profile.get("duplicate_rows", 0),
        "date_coverage": profile.get("date_coverage", {}),
        "columns": safe_cols,
    }

    if ai.is_configured():
        try:
            system_prompt = prompts.load("understand_v1")
            parsed, meta = ai.generate_json(system_prompt, json.dumps(payload, indent=2))
            parsed = _normalize_knowledge_roles(parsed, profile)
            parsed["ai_generated"] = True
            parsed["model"] = meta.model
            return parsed
        except Exception as exc:
            fallback = _heuristic_understanding(profile)
            fallback["ai_error"] = str(exc)
            return fallback

    return _heuristic_understanding(profile)


def _normalize_knowledge_roles(knowledge: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    """Ensure every column has consistent analysis_role, aggregation, direction, and summable."""
    pii_set = set(profile.get("pii_columns") or [])
    for c in knowledge.get("columns") or []:
        name = c.get("name", "")
        arole = c.get("analysis_role")
        old_role = c.get("role", "attribute")
        if arole not in ("outcome", "factor", "date", "id", "ignore"):
            if name in pii_set or old_role == "text":
                arole = "ignore"
            elif old_role == "identifier":
                arole = "id"
            elif old_role == "date":
                arole = "date"
            elif old_role in ("metric", "rate"):
                arole = "outcome"
            else:
                arole = "factor"
            c["analysis_role"] = arole

        agg = c.get("aggregation")
        if agg not in ("sum", "average", "none"):
            if arole in ("date", "id", "ignore") or old_role in ("dimension", "flag", "identifier", "date", "text"):
                agg = "none"
            elif c.get("summable") is True and old_role != "rate":
                agg = "sum"
            else:
                agg = "average"
            c["aggregation"] = agg

        if arole in ("date", "id", "ignore"):
            c["aggregation"] = "none"
        c["summable"] = c["aggregation"] == "sum"

        if arole == "outcome":
            if c.get("direction") not in ("higher_is_better", "lower_is_better", "neutral"):
                c["direction"] = "neutral"
        else:
            c["direction"] = None

    # Normalize single primary_outcome
    num_names = {
        c["name"]
        for c in profile.get("columns", [])
        if c.get("logical_type") in ("integer", "float", "decimal")
    }
    outcome_names = [
        c["name"]
        for c in (knowledge.get("columns") or [])
        if c.get("analysis_role") == "outcome" and c.get("name") in num_names
    ]
    po = knowledge.get("primary_outcome")
    if not po or po not in num_names:
        imp = [m for m in (knowledge.get("important_metrics") or []) if m in num_names]
        po = imp[0] if imp else (outcome_names[0] if outcome_names else (next(iter(sorted(num_names)), None)))
    knowledge["primary_outcome"] = po
    if not knowledge.get("primary_outcome_reason") and po:
        knowledge["primary_outcome_reason"] = f"Selected '{po}' as the primary numeric outcome."
    return knowledge


def _heuristic_understanding(profile: dict[str, Any]) -> dict[str, Any]:
    """Domain-agnostic structural fallback when AI is unavailable."""
    row_count = max(profile.get("row_count", 1), 1)
    pii_set = set(profile.get("pii_columns") or [])
    cols_out: list[dict[str, Any]] = []
    outcomes: list[str] = []
    cat_factors: list[str] = []

    for c in profile.get("columns", []):
        name = c["name"]
        ltype = c["logical_type"]
        n_uniq = c["distinct_count"]
        low = name.lower()

        is_id = n_uniq == row_count and (ltype == "string" or "id" in low or "code" in low)
        is_rate_like = any(k in low for k in ("rate", "ratio", "pct", "percent", "score", "index", "avg", "mean", "duration", "time"))
        is_attr_num = any(k in low for k in ("age", "tenure", "year", "experience", "hour", "month", "day"))
        date_kind = None

        if name in pii_set:
            role = "text"
            analysis_role = "ignore"
            aggregation = "none"
            direction = None
            summable = False
        elif ltype in ("date", "timestamp"):
            role = "date"
            analysis_role = "date"
            aggregation = "none"
            direction = None
            summable = False
            attr_kw = ("hire", "join", "birth", "dob", "start", "signup", "created", "graduat")
            date_kind = "attribute_date" if any(k in low for k in attr_kw) else "event_date"
        elif is_id:
            role = "identifier"
            analysis_role = "id"
            aggregation = "none"
            direction = None
            summable = False
        elif ltype in ("integer", "float", "decimal"):
            if is_attr_num or n_uniq <= 2:
                role = "attribute"
                analysis_role = "factor"
                aggregation = "average"
                direction = None
                summable = False
            else:
                role = "rate" if is_rate_like else "metric"
                analysis_role = "outcome"
                aggregation = "average" if is_rate_like else "sum"
                direction = "neutral"
                summable = aggregation == "sum"
                outcomes.append(name)
        elif ltype == "string" and 1 < n_uniq <= min(50, max(2, row_count // 2)):
            role = "dimension"
            analysis_role = "factor"
            aggregation = "none"
            direction = None
            summable = False
            cat_factors.append(name)
        else:
            role = "attribute"
            analysis_role = "factor"
            aggregation = "none"
            direction = None
            summable = False

        cols_out.append(
            {
                "name": name,
                "meaning": name.replace("_", " ").title(),
                "analysis_role": analysis_role,
                "aggregation": aggregation,
                "direction": direction,
                "role": role,
                "date_kind": date_kind,
                "unit": None,
                "summable": summable,
                "confidence": 0.55,
                "needs_confirmation": True,
            }
        )

    return {
        "row_grain": "Each row represents one record in the uploaded table.",
        "subject_area": "General tabular dataset",
        "summary": f"Dataset with {profile['row_count']} rows and {profile['column_count']} columns.",
        "columns": cols_out,
        "important_metrics": outcomes[:4],
        "candidate_dimensions": cat_factors[:4],
        "candidate_formulas": [],
        "candidate_relationships": [],
        "overall_confidence": 0.55,
        "ai_generated": False,
    }


def _chart_matches_schema(spec: dict[str, Any] | None, result: VerifiedResult) -> bool:
    if spec is None:
        return True
    schema_cols = {c.name for c in result.schema_}
    enc = spec.get("encoding") or {}
    for axis in ("x", "y", "x2", "y2", "color"):
        entry = enc.get(axis)
        if isinstance(entry, dict) and entry.get("field"):
            # Skip synthetic 'pair' field created for correlation bar chart
            if entry["field"] == "pair" and {"a", "b", "coefficient"}.issubset(schema_cols):
                continue
            if entry["field"] not in schema_cols:
                return False
    return True


def _validate_and_fix_card(
    card: dict[str, Any],
    probe: ProbeSpec,
    result: VerifiedResult,
    score_info: dict[str, Any],
    outcomes_set: set[str],
) -> dict[str, Any] | None:
    """Card quality gate before showing a card:
    1. Concerns an outcome (if outcomes exist)
    2. Difference is big enough to matter (score >= 0.25, effect >= 0.20)
    3. Sample is adequate (rows_scanned >= 15, row_count >= 1)
    4. Chart matches the text & schema
    5. Warnings & reliability flags match VerifiedResult
    6. No unsupported causal claim
    """
    if outcomes_set:
        tcols = set(probe.target_columns or [])
        if probe.outcome_column not in outcomes_set and not (tcols & outcomes_set):
            return None

    if score_info["score"] < 0.25 or score_info["effect_size"] < 0.20:
        return None

    if (result.execution.rows_scanned or 0) < 15 or result.row_count < 1:
        return None

    # Ensure chart matches VerifiedResult schema and focus column
    if not _chart_matches_schema(card.get("chart_spec"), result):
        card["chart_spec"] = build_vegalite_spec(
            result, chart_goal="auto", title=card["title"], focus_column=probe.outcome_column
        )
        if not _chart_matches_schema(card.get("chart_spec"), result):
            card["chart_spec"] = None

    # Sync warnings & reliability flags directly from VerifiedResult
    card["warnings"] = [w.model_dump(mode="json") for w in result.warnings]
    card["reliability_flags"] = list(result.reliability.flags)

    # Guard against unsupported causal claims
    text_blob = f"{card.get('key_finding', '')} {card.get('narrative', '')}"
    if CAUSAL_CLAIM_RE.search(text_blob) and "does not prove causation" not in text_blob.lower():
        card["narrative"] = (
            card.get("narrative", "").rstrip()
            + " Note: this pattern reflects an observed association and does not prove causation."
        )

    return card


def build_validated_suggestions(
    catalog: DatasetCatalogSnapshot,
    resolver: LocalDatasetResolver,
    outcomes: list[str],
    outcome_aggs: dict[str, str],
    cat_factors: list[str],
    event_dates: list[str],
) -> list[str]:
    """Build up to 3 suggested questions that each correspond to a valid slate-analytics-1 plan."""
    candidates: list[tuple[str, ExecutionPlan]] = []

    if outcomes and cat_factors:
        out_col, fac = outcomes[0], cat_factors[0]
        fn = "sum" if outcome_aggs.get(out_col) == "sum" else "mean"
        verb = "total" if fn == "sum" else "average"
        candidates.append(
            (
                f"What is the {verb} {out_col} by {fac}?",
                ExecutionPlan(
                    plan_id="sug_1",
                    dataset_id=catalog.dataset_id,
                    dataset_version_id=catalog.dataset_version_id,
                    steps=[
                        ExecutionStep(
                            step_id="s1",
                            op="aggregate",
                            params={
                                "group_keys": [fac],
                                "aggregations": [
                                    {"fn": fn, "column": out_col, "alias": f"{fn}_{out_col}"},
                                    {"fn": "count_rows", "alias": "row_count"},
                                ],
                            },
                            input=DatasetInputRef(),
                            output_name="out",
                        )
                    ],
                    outputs=[OutputDecl(name="out", from_step="s1")],
                ),
            )
        )

    if outcomes and event_dates:
        out_col, dcol = outcomes[0], event_dates[0]
        fn = "sum" if outcome_aggs.get(out_col) == "sum" else "mean"
        candidates.append(
            (
                f"How does {out_col} change by month over {dcol}?",
                ExecutionPlan(
                    plan_id="sug_2",
                    dataset_id=catalog.dataset_id,
                    dataset_version_id=catalog.dataset_version_id,
                    steps=[
                        ExecutionStep(
                            step_id="s1",
                            op="time_bucket",
                            params={"column": dcol, "grain": "month", "output_column": "period"},
                            input=DatasetInputRef(),
                            output_name="b",
                        ),
                        ExecutionStep(
                            step_id="s2",
                            op="aggregate",
                            params={
                                "group_keys": ["period"],
                                "aggregations": [{"fn": fn, "column": out_col, "alias": f"{fn}_{out_col}"}],
                            },
                            input=StepInputRef(step_id="s1"),
                            depends_on=["s1"],
                            output_name="out",
                        ),
                    ],
                    outputs=[OutputDecl(name="out", from_step="s2")],
                ),
            )
        )

    if len(outcomes) >= 2:
        a, b = outcomes[0], outcomes[1]
        candidates.append(
            (
                f"Are {a} and {b} correlated?",
                ExecutionPlan(
                    plan_id="sug_3",
                    dataset_id=catalog.dataset_id,
                    dataset_version_id=catalog.dataset_version_id,
                    steps=[
                        ExecutionStep(
                            step_id="s1",
                            op="correlation",
                            params={"columns": [a, b], "min_n": 20},
                            input=DatasetInputRef(),
                            output_name="out",
                        )
                    ],
                    outputs=[OutputDecl(name="out", from_step="s1")],
                ),
            )
        )
    elif outcomes:
        out_col = outcomes[0]
        candidates.append(
            (
                f"Which rows have unusual {out_col} values?",
                ExecutionPlan(
                    plan_id="sug_4",
                    dataset_id=catalog.dataset_id,
                    dataset_version_id=catalog.dataset_version_id,
                    steps=[
                        ExecutionStep(
                            step_id="s1",
                            op="anomaly_score",
                            params={"column": out_col, "method": "zscore"},
                            input=DatasetInputRef(),
                            output_name="out",
                        )
                    ],
                    outputs=[OutputDecl(name="out", from_step="s1")],
                ),
            )
        )

    valid_questions: list[str] = []
    for q_text, plan in candidates:
        vr = validate_plan(plan, resolver)
        if vr.valid:
            valid_questions.append(q_text)
        if len(valid_questions) >= 3:
            break
    return valid_questions


def _is_bounded_scale(col_profile: dict[str, Any] | None) -> bool:
    """Detect narrow bounded scales (such as 1-5 or 0-10 ratings) whose endpoints are not true outliers."""
    if not col_profile:
        return False
    mn = col_profile.get("min")
    mx = col_profile.get("max")
    distinct = col_profile.get("distinct_count") or 0
    if isinstance(mn, (int, float)) and isinstance(mx, (int, float)):
        span = mx - mn
        if 0 <= mn and mx <= 10.0 and span <= 10.0 and distinct <= 100:
            return True
    return False


def run_automatic_first_analysis(
    profile: dict[str, Any],
    existing_knowledge: dict[str, Any] | None,
    catalog: DatasetCatalogSnapshot,
    resolver: LocalDatasetResolver,
    cache: ResultCache,
    ai: AIProvider,
    prompts: PromptLoader,
    primary_outcome_override: str | None = None,
) -> dict[str, Any]:
    """Role-driven Automatic First Analysis focused on ONE primary_outcome."""
    knowledge = existing_knowledge or understand_dataset(profile, ai, prompts)
    if primary_outcome_override:
        knowledge = dict(knowledge)
        knowledge["primary_outcome"] = primary_outcome_override
        knowledge["primary_outcome_reason"] = f"User selected '{primary_outcome_override}' as the primary outcome."
    knowledge = _normalize_knowledge_roles(knowledge, profile)
    knowledge = verify_proposed_formulas(knowledge, catalog, resolver)

    col_meta = {c["name"]: c for c in (knowledge.get("columns") or [])}
    col_profiles = {c["name"]: c for c in (profile.get("columns") or [])}
    col_types = {c.name: c.logical_type for c in catalog.columns}

    primary_outcome = knowledge.get("primary_outcome")
    outcomes = [primary_outcome] if primary_outcome and col_types.get(primary_outcome) in ("integer", "float", "decimal") else []
    if not outcomes:
        outcomes = [
            c.name for c in catalog.columns if c.logical_type in ("integer", "float", "decimal")
        ][:1]

    outcome_aggs = {
        name: col_meta.get(name, {}).get("aggregation", "average")
        for name in outcomes
    }
    summable_metrics = [name for name, agg in outcome_aggs.items() if agg == "sum"]

    cat_factors = [
        c["name"]
        for c in (knowledge.get("columns") or [])
        if c.get("analysis_role") == "factor" and col_types.get(c["name"]) == "string"
    ]
    # Numeric factors include both explicit factor columns and secondary numeric outcomes (for correlation vs primary_outcome)
    num_factors = [
        c["name"]
        for c in (knowledge.get("columns") or [])
        if c["name"] != (outcomes[0] if outcomes else "")
        and col_types.get(c["name"]) in ("integer", "float", "decimal")
        and c.get("analysis_role") in ("factor", "outcome")
    ]

    attr_date_kw = ("hire", "join", "birth", "dob", "start", "signup", "created", "graduat")
    event_dates = [
        c["name"]
        for c in (knowledge.get("columns") or [])
        if c.get("analysis_role") == "date"
        and c.get("date_kind") != "attribute_date"
        and not any(k in c["name"].lower() for k in attr_date_kw)
    ]

    probes = build_discovery_probes(
        catalog=catalog,
        summable_metrics=summable_metrics,
        important_metrics=outcomes,
        dimensions=cat_factors,
        date_columns=event_dates,
        outcome_aggregations=outcome_aggs,
        numeric_factors=num_factors,
        max_probes=40,
        max_corr_pairs=30,
    )
    # Filter out anomaly_scan if primary outcome is a bounded rating/discrete scale
    probes = [
        p for p in probes
        if not (p.probe_kind == "anomaly_scan" and _is_bounded_scale(col_profiles.get(p.outcome_column or "")))
    ]

    MIN_CARD_SCORE = 0.25
    scored_candidates: list[dict[str, Any]] = []

    def _run_probe(probe: ProbeSpec) -> dict[str, Any] | None:
        try:
            resp = execute_plan(probe.plan, resolver, cache=cache)
            if not resp.results:
                return None
            res = resp.results[0]
            if "multiple_comparisons_risk" not in res.reliability.flags:
                res.reliability.flags.append("multiple_comparisons_risk")
            si = score_verified_result(
                res,
                probe_kind=probe.probe_kind,
                metric_importance=probe.metric_importance,
            )
            if res.row_count > 0 and si["score"] >= MIN_CARD_SCORE:
                return {"probe": probe, "result": res, "score_info": si}
        except Exception:
            return None
        return None

    for probe in probes:
        item = _run_probe(probe)
        if item:
            scored_candidates.append(item)

    # Control for the strongest categorical factor to see if secondary factors still matter
    factor_hits = [
        c for c in scored_candidates
        if c["probe"].probe_kind == "share_concentration"
        and c["probe"].factor_column
        and c["probe"].outcome_column
    ]
    if factor_hits and len(cat_factors) >= 2:
        factor_hits.sort(key=lambda x: x["score_info"]["score"], reverse=True)
        strongest = factor_hits[0]["probe"]
        primary_out = strongest.outcome_column
        ctrl_fac = strongest.factor_column
        assert primary_out and ctrl_fac
        for sec_fac in cat_factors:
            if sec_fac != ctrl_fac:
                ctrl_probe = build_controlled_probe(catalog, primary_out, ctrl_fac, sec_fac)
                ctrl_item = _run_probe(ctrl_probe)
                if ctrl_item:
                    scored_candidates.append(ctrl_item)
                break

    scored_candidates.sort(key=lambda x: x["score_info"]["score"], reverse=True)
    top_candidates = scored_candidates[:5]

    overall_summary = ""
    explained_by_rid: dict[str, dict[str, Any]] = {}

    if top_candidates and ai.is_configured():
        try:
            system_prompt = prompts.load("explain_discovery_v1")
            payload = {
                "subject_area": knowledge.get("subject_area"),
                "row_grain": knowledge.get("row_grain"),
                "findings": [
                    {
                        "result_id": c["result"].result_id,
                        "probe_title": c["probe"].title,
                        "probe_kind": c["probe"].probe_kind,
                        "score": c["score_info"]["score"],
                        "score_detail": c["score_info"]["detail"],
                        "row_count": c["result"].row_count,
                        "preview_rows": c["result"].preview_rows[:15],
                        "reliability": c["result"].reliability.model_dump(mode="json"),
                        "stats_notes": c["result"].stats_notes,
                    }
                    for c in top_candidates
                ],
            }
            parsed, _ = ai.generate_json(system_prompt, json.dumps(payload, indent=2))
            overall_summary = parsed.get("overall_summary", "")
            for card in parsed.get("cards") or []:
                rid = card.get("result_id")
                if rid:
                    explained_by_rid[rid] = card
        except Exception:
            overall_summary = "Automatic analysis completed using deterministic DuckDB probes."
    elif top_candidates:
        overall_summary = (
            f"Found {len(top_candidates)} notable pattern(s) in '{knowledge.get('subject_area', 'dataset')}'. "
            "Configure GEMINI_API_KEY in .env for AI narratives."
        )
    else:
        overall_summary = "Nothing strongly notable stood out in the automated checks. Try asking a specific question below."

    if not knowledge.get("ai_generated"):
        overall_summary = (
            f"Column meanings were guessed without AI, so check that '{primary_outcome}' "
            "is the right column to analyze. " + overall_summary
        )

    outcomes_set = set(outcomes)
    validated_suggestions = build_validated_suggestions(
        catalog, resolver, outcomes, outcome_aggs, cat_factors, event_dates
    )

    cards: list[dict[str, Any]] = []
    passed_results: list[VerifiedResult] = []
    for c in top_candidates:
        res = c["result"]
        probe = c["probe"]
        si = c["score_info"]
        ai_card = explained_by_rid.get(res.result_id, {})
        title = ai_card.get("title") or probe.title
        narrative = (
            ai_card.get("narrative")
            or f"{si['detail']}. Computed deterministically across {res.execution.rows_scanned or profile['row_count']} rows."
        )
        key_finding = ai_card.get("key_finding") or si["detail"]
        chart_goal = ai_card.get("chart_goal") or "auto"

        raw_card = {
            "card_id": str(uuid.uuid4()),
            "kind": "discovery",
            "title": title,
            "question": None,
            "narrative": narrative,
            "key_finding": key_finding,
            "evidence": [
                {
                    "result_id": res.result_id,
                    "field": probe.probe_kind,
                    "value": si["detail"],
                    "note": f"Interestingness score: {si['score']}",
                }
            ],
            "recommendation": ai_card.get("recommendation"),
            "confidence": ai_card.get("confidence") or ("high" if si["reliability_factor"] >= 0.9 else "medium"),
            "assumptions": [],
            "follow_up_questions": validated_suggestions,
            "result_ids": [res.result_id],
            "chart_spec": build_vegalite_spec(
                res, chart_goal=chart_goal, title=title, focus_column=probe.outcome_column
            ),
            "table": {
                "columns": [col.model_dump(mode="json") for col in res.schema_],
                "rows": res.preview_rows[:50],
                "row_count": res.row_count,
            },
            "warnings": [w.model_dump(mode="json") for w in res.warnings],
            "reliability_flags": list(res.reliability.flags),
            "score": si["score"],
            "working": build_working_explanation(probe.plan, [res]),
        }

        checked = _validate_and_fix_card(raw_card, probe, res, si, outcomes_set)
        if checked is not None:
            cards.append(checked)
            passed_results.append(res)

    return {
        "knowledge": knowledge,
        "overall_summary": overall_summary,
        "cards": cards,
        "verified_results": passed_results,
        "probes_run": len(probes),
        "suggested_questions": validated_suggestions,
    }
