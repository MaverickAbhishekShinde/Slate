from __future__ import annotations

import json
import uuid
from typing import Any

from pydantic import ValidationError as PydanticValidationError

from slate_analytics import (
    ExecutionPlan,
    LocalDatasetResolver,
    validate_plan,
)
from slate_api.ai.provider import AIProvider, PromptLoader


MAX_REPLANS = 2


def plan_question(
    question: str,
    dataset_id: str,
    dataset_version_id: str,
    columns: list[dict[str, str]],
    knowledge: dict[str, Any] | None,
    session_context: list[dict[str, Any]],
    resolver: LocalDatasetResolver,
    ai: AIProvider,
    prompts: PromptLoader,
) -> dict[str, Any]:
    """Generate and validate a slate-analytics-1 ExecutionPlan with up to 2 replans."""
    if not ai.is_configured():
        return {
            "status": "error",
            "reason": "AI planner is not configured because GEMINI_API_KEY is missing in .env.",
            "suggested_question": "Add GEMINI_API_KEY to .env and retry, or run deterministic discovery.",
        }

    system_prompt = prompts.load("plan_v1")
    schema_summary = [{"name": c["name"], "type": c["logical_type"]} for c in columns]
    knowledge_summary = None
    if knowledge:
        knowledge_summary = {
            "row_grain": knowledge.get("row_grain"),
            "subject_area": knowledge.get("subject_area"),
            "columns": [
                {
                    "name": c.get("name"),
                    "meaning": c.get("meaning"),
                    "role": c.get("role"),
                    "summable": c.get("summable"),
                    "unit": c.get("unit"),
                }
                for c in (knowledge.get("columns") or [])
            ],
        }

    feedback_errors: list[dict[str, Any]] = []
    attempts = 0
    total_in_tok = 0
    total_out_tok = 0

    for attempt in range(MAX_REPLANS + 1):
        attempts = attempt + 1
        user_payload = json.dumps(
            {
                "question": question,
                "dataset_id": dataset_id,
                "dataset_version_id": dataset_version_id,
                "schema": schema_summary,
                "knowledge": knowledge_summary,
                "recent_session_findings": session_context[-4:],
                "previous_validation_errors": feedback_errors if feedback_errors else None,
            },
            indent=2,
        )

        try:
            raw_plan, ai_meta = ai.generate_json(system_prompt, user_payload)
            total_in_tok += ai_meta.input_tokens
            total_out_tok += ai_meta.output_tokens
        except Exception as exc:
            return {
                "status": "error",
                "reason": f"Planner call failed: {exc}",
                "suggested_question": "Try rephrasing your question or check your API key.",
                "attempts": attempts,
            }

        if raw_plan.get("unanswerable"):
            return {
                "status": "unanswerable",
                "reason": raw_plan.get("reason") or "This question cannot be answered from the available columns.",
                "suggested_question": raw_plan.get("suggested_question")
                or f"Summarize the key metrics in this dataset.",
                "attempts": attempts,
                "tokens": {"input": total_in_tok, "output": total_out_tok},
            }

        # Normalize identity & provenance fields so the model cannot spoof dataset IDs
        raw_plan["plan_id"] = str(uuid.uuid4())
        raw_plan["plan_schema_version"] = "slate-analytics-1"
        raw_plan["dataset_id"] = dataset_id
        raw_plan["dataset_version_id"] = dataset_version_id
        raw_plan["provenance"] = {
            "planner_prompt_version": "plan_v1",
            "planner_model": ai.model_name,
        }

        try:
            plan = ExecutionPlan.model_validate(raw_plan)
        except PydanticValidationError as exc:
            feedback_errors = [
                {
                    "code": "PLAN_INVALID",
                    "path": ".".join(str(x) for x in e.get("loc", [])),
                    "message": e.get("msg", "Invalid plan JSON"),
                    "fix_hint": "Ensure steps, params, input, depends_on, and outputs match slate-analytics-1.",
                }
                for e in exc.errors()[:5]
            ]
            continue

        vr = validate_plan(plan, resolver)
        if vr.valid:
            return {
                "status": "valid",
                "plan": plan,
                "attempts": attempts,
                "tokens": {"input": total_in_tok, "output": total_out_tok},
            }

        feedback_errors = [
            {
                "code": e.code.value,
                "path": e.path,
                "message": e.message,
                "fix_hint": e.fix_hint,
            }
            for e in vr.errors[:6]
        ]

    return {
        "status": "invalid_after_replans",
        "reason": "Could not produce a valid execution plan after 2 repair attempts.",
        "errors": feedback_errors,
        "suggested_question": f"Try asking a simpler question using columns: {', '.join(c['name'] for c in columns[:6])}.",
        "attempts": attempts,
        "tokens": {"input": total_in_tok, "output": total_out_tok},
    }
