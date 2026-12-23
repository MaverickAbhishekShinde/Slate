from __future__ import annotations

import json
import uuid
from typing import Any

from slate_analytics import ExecutionPlan, VerifiedResult
from slate_api.ai.provider import AIProvider, PromptLoader


def build_working_explanation(
    plan: ExecutionPlan,
    results: list[VerifiedResult],
) -> dict[str, Any]:
    """Plain-language 'How was this calculated?' payload for every Analysis Card."""
    steps_desc: list[str] = []
    filters_desc: list[str] = []
    for s in plan.steps:
        if s.op == "filter":
            filters_desc.append(json.dumps(s.params.get("predicate", {})))
            steps_desc.append(f"Filtered rows ({s.step_id})")
        elif s.op == "aggregate":
            gkeys = ", ".join(s.params.get("group_keys") or []) or "all rows"
            aggs = ", ".join(
                f"{a.get('fn')}({a.get('column') or '*'}) as {a.get('alias')}"
                for a in s.params.get("aggregations") or []
            )
            steps_desc.append(f"Grouped by {gkeys} and calculated {aggs}")
        elif s.op == "time_bucket":
            steps_desc.append(
                f"Grouped date '{s.params.get('column')}' by {s.params.get('grain')}"
            )
        elif s.op == "derive":
            cols = ", ".join(c.get("name", "") for c in s.params.get("columns") or [])
            steps_desc.append(f"Calculated derived column(s): {cols}")
        elif s.op == "sort":
            keys = ", ".join(
                f"{k.get('column')} {k.get('direction', 'asc')}"
                for k in s.params.get("keys") or []
            )
            steps_desc.append(f"Sorted by {keys}")
        elif s.op == "limit":
            steps_desc.append(f"Kept top {s.params.get('n')} row(s)")
        elif s.op == "share":
            steps_desc.append(f"Calculated share of total for '{s.params.get('value_column')}'")
        elif s.op == "rank":
            steps_desc.append(f"Ranked rows into '{s.params.get('rank_column')}'")
        elif s.op == "compare":
            steps_desc.append("Compared two filtered slices side by side")
        elif s.op == "change":
            steps_desc.append(
                f"Calculated {s.params.get('mode', 'relative')} change between '{s.params.get('baseline_column')}' and '{s.params.get('current_column')}'"
            )
        elif s.op == "distribution":
            steps_desc.append(f"Computed distribution of '{s.params.get('column')}'")
        elif s.op == "percentile":
            steps_desc.append(
                f"Computed percentiles {s.params.get('probs')} of '{s.params.get('column')}'"
            )
        elif s.op == "correlation":
            steps_desc.append("Computed pairwise Pearson correlation")
        elif s.op == "anomaly_score":
            steps_desc.append(
                f"Scored unusual values in '{s.params.get('column')}' using {s.params.get('method', 'both')}"
            )
        elif s.op == "describe":
            steps_desc.append("Computed summary statistics")
        else:
            steps_desc.append(f"Ran {s.op}")

    warnings = [w.message for r in results for w in r.warnings]
    flags = sorted({f for r in results for f in r.reliability.flags})
    rows_scanned = max((r.execution.rows_scanned or 0 for r in results), default=0)
    duration_ms = round(sum(r.execution.duration_ms for r in results), 2)
    engine_ver = results[0].execution.engine_version if results else "duckdb"

    return {
        "steps": steps_desc,
        "filters": filters_desc,
        "rows_scanned": rows_scanned,
        "rows_returned": sum(r.row_count for r in results),
        "warnings": warnings,
        "reliability_flags": flags,
        "engine": f"DuckDB {engine_ver}",
        "duration_ms": duration_ms,
        "plan_id": plan.plan_id,
        "result_ids": [r.result_id for r in results],
    }


def build_vegalite_spec(
    result: VerifiedResult,
    chart_goal: str = "auto",
    title: str = "",
    focus_column: str | None = None,
) -> dict[str, Any] | None:
    """Build a dynamic Vega-Lite v5 specification strictly bound to VerifiedResult data."""
    rows = result.preview_rows
    if not rows or chart_goal == "none":
        return None

    cols = result.schema_
    col_names = {c.name for c in cols}
    num_cols = [c.name for c in cols if c.logical_type in ("integer", "float", "decimal")]
    temp_cols = [c.name for c in cols if c.logical_type in ("date", "timestamp")]
    cat_cols = [c.name for c in cols if c.logical_type == "string"]

    base: dict[str, Any] = {
        "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
        "title": title or result.output_name,
        "data": {"values": rows[:100]},
        "width": "container",
        "height": 260,
        "config": {"view": {"stroke": "transparent"}},
    }

    # Outlier / anomaly table -> plot the actual focus_column vs anomaly_zscore
    if {"anomaly_zscore", "is_anomaly"}.issubset(col_names) and focus_column and focus_column in col_names:
        return {
            **base,
            "mark": {"type": "circle", "tooltip": True, "size": 70, "color": "#111111"},
            "encoding": {
                "x": {"field": focus_column, "type": "quantitative", "title": focus_column},
                "y": {"field": "anomaly_zscore", "type": "quantitative", "title": "Z-score"},
                "tooltip": [
                    {"field": focus_column, "type": "quantitative"},
                    {"field": "anomaly_zscore", "type": "quantitative", "format": ".2f"},
                ],
            },
        }

    # Histogram from distribution op
    if {"bin_start", "bin_end", "count"}.issubset({c.name for c in cols}):
        return {
            **base,
            "mark": {"type": "bar", "tooltip": True, "color": "#4f46e5"},
            "encoding": {
                "x": {"field": "bin_start", "bin": {"binned": True}, "title": "Range"},
                "x2": {"field": "bin_end"},
                "y": {"field": "count", "type": "quantitative", "title": "Count"},
                "tooltip": [
                    {"field": "bin_start", "type": "quantitative", "title": "From"},
                    {"field": "bin_end", "type": "quantitative", "title": "To"},
                    {"field": "count", "type": "quantitative", "title": "Count"},
                ],
            },
        }

    # Correlation table -> bar chart of coefficients
    if {"a", "b", "coefficient"}.issubset({c.name for c in cols}):
        labeled = [
            {**r, "pair": f"{r.get('a')} vs {r.get('b')}"}
            for r in rows
            if r.get("coefficient") is not None
        ]
        if not labeled:
            return None
        return {
            **base,
            "data": {"values": labeled},
            "mark": {"type": "bar", "tooltip": True},
            "encoding": {
                "y": {"field": "pair", "type": "nominal", "sort": "-x", "title": "Pair"},
                "x": {
                    "field": "coefficient",
                    "type": "quantitative",
                    "scale": {"domain": [-1, 1]},
                    "title": "Pearson r",
                },
                "color": {
                    "condition": {"test": "datum.coefficient >= 0", "value": "#0d9488"},
                    "value": "#e11d48",
                },
                "tooltip": [
                    {"field": "pair", "type": "nominal"},
                    {"field": "coefficient", "type": "quantitative", "format": ".3f"},
                    {"field": "n", "type": "quantitative"},
                ],
            },
        }

    # Time trend -> line chart
    if temp_cols and num_cols and (chart_goal in ("trend", "auto")):
        x_col = temp_cols[0]
        y_col = (
            next((n for n in num_cols if focus_column and (n == focus_column or n == f"avg_{focus_column}" or n == f"sum_{focus_column}")), None)
            or next((n for n in num_cols if n.startswith("avg_")), None)
            or num_cols[0]
        )
        return {
            **base,
            "mark": {"type": "line", "point": True, "tooltip": True, "color": "#4f46e5"},
            "encoding": {
                "x": {"field": x_col, "type": "temporal", "title": x_col},
                "y": {"field": y_col, "type": "quantitative", "title": y_col},
                "tooltip": [
                    {"field": x_col, "type": "temporal"},
                    {"field": y_col, "type": "quantitative"},
                ],
            },
        }

    # Categorical comparison / composition -> bar chart
    if cat_cols and num_cols and len(rows) > 1:
        x_col = cat_cols[0]
        focus_y = next((n for n in num_cols if focus_column and (n == focus_column or n == f"avg_{focus_column}" or n == f"total_{focus_column}")), None)
        avg_col = next((n for n in num_cols if n.startswith("avg_")), None)
        y_col = focus_y or avg_col or next(
            (n for n in num_cols if n not in ("rank", "rnk", "row_count", "records")),
            num_cols[0],
        )
        return {
            **base,
            "mark": {"type": "bar", "tooltip": True, "color": "#4f46e5", "cornerRadiusEnd": 3},
            "encoding": {
                "x": {"field": x_col, "type": "nominal", "sort": "-y", "title": x_col},
                "y": {"field": y_col, "type": "quantitative", "title": y_col},
                "tooltip": [
                    {"field": x_col, "type": "nominal"},
                    {"field": y_col, "type": "quantitative"},
                ],
            },
        }

    # Two numeric columns -> scatter
    if len(num_cols) >= 2 and len(rows) >= 3 and chart_goal in ("relationship", "anomaly"):
        return {
            **base,
            "mark": {"type": "circle", "tooltip": True, "size": 65, "color": "#4f46e5"},
            "encoding": {
                "x": {"field": num_cols[0], "type": "quantitative", "title": num_cols[0]},
                "y": {"field": num_cols[1], "type": "quantitative", "title": num_cols[1]},
                "tooltip": [
                    {"field": num_cols[0], "type": "quantitative"},
                    {"field": num_cols[1], "type": "quantitative"},
                ],
            },
        }

    return None


def generate_insight_card(
    question: str,
    plan: ExecutionPlan,
    results: list[VerifiedResult],
    ai: AIProvider,
    prompts: PromptLoader,
) -> dict[str, Any]:
    """Generate an evidence-grounded Analysis Card citing exact result_ids."""
    primary = results[0]
    working = build_working_explanation(plan, results)

    # Compact payload sent to LLM (capped preview rows, never raw dataset)
    ai_input = {
        "question": question,
        "intent": plan.intent,
        "results": [
            {
                "result_id": r.result_id,
                "output_name": r.output_name,
                "status": r.status,
                "row_count": r.row_count,
                "schema": [c.model_dump(mode="json") for c in r.schema_],
                "preview_rows": r.preview_rows[:25],
                "warnings": [w.model_dump(mode="json") for w in r.warnings],
                "reliability": r.reliability.model_dump(mode="json"),
                "stats_notes": r.stats_notes,
            }
            for r in results
        ],
    }

    insight_data: dict[str, Any]
    if ai.is_configured():
        try:
            system_prompt = prompts.load("insight_v1")
            parsed, _ = ai.generate_json(system_prompt, json.dumps(ai_input, indent=2))
            insight_data = parsed
        except Exception:
            insight_data = _deterministic_fallback_insight(question, primary)
    else:
        insight_data = _deterministic_fallback_insight(question, primary)

    chart_goal = insight_data.get("chart_goal", "auto")
    chart_spec = build_vegalite_spec(primary, chart_goal=chart_goal, title=insight_data.get("title", ""))

    return {
        "card_id": str(uuid.uuid4()),
        "kind": "question_answer",
        "title": insight_data.get("title") or question,
        "question": question,
        "narrative": insight_data.get("narrative") or "",
        "key_finding": insight_data.get("key_finding") or "",
        "evidence": insight_data.get("evidence") or [],
        "recommendation": insight_data.get("recommendation"),
        "confidence": insight_data.get("confidence", "medium"),
        "assumptions": insight_data.get("assumptions") or [],
        "follow_up_questions": insight_data.get("follow_up_questions") or [],
        "result_ids": [r.result_id for r in results],
        "chart_spec": chart_spec,
        "table": {
            "columns": [c.model_dump(mode="json") for c in primary.schema_],
            "rows": primary.preview_rows[:100],
            "row_count": primary.row_count,
        },
        "warnings": [w.model_dump(mode="json") for r in results for w in r.warnings],
        "reliability_flags": sorted({f for r in results for f in r.reliability.flags}),
        "working": working,
    }


def _deterministic_fallback_insight(question: str, result: VerifiedResult) -> dict[str, Any]:
    if result.row_count == 0:
        return {
            "title": "No matching data found",
            "narrative": f"The query ran successfully on DuckDB and returned 0 rows.",
            "key_finding": "No rows matched the query criteria.",
            "evidence": [],
            "recommendation": "Try broadening your filters or checking column values.",
            "confidence": "high",
            "assumptions": [],
            "follow_up_questions": ["Summarize the entire dataset instead."],
            "chart_goal": "none",
        }
    return {
        "title": result.output_name.replace("_", " ").title(),
        "narrative": f"Computed {result.row_count} verified row(s) using DuckDB. Configure GEMINI_API_KEY in .env for AI narrative synthesis.",
        "key_finding": f"Verified result contains {result.row_count} row(s).",
        "evidence": [
            {
                "result_id": result.result_id,
                "field": result.schema_[0].name if result.schema_ else "row_count",
                "value": result.preview_rows[0].get(result.schema_[0].name) if result.preview_rows and result.schema_ else result.row_count,
                "note": "First verified row",
            }
        ],
        "recommendation": None,
        "confidence": "medium",
        "assumptions": [],
        "follow_up_questions": [],
        "chart_goal": "auto",
    }
