from __future__ import annotations

from typing import Any
from slate_analytics.canonical.hash import canonical_json, sha256_hex
from slate_analytics.models.plan import ExecutionPlan
from slate_analytics.validation.dag import topo_sort_steps
from slate_analytics.version import ENGINE_VERSION, PLAN_SCHEMA_VERSION


def canonicalize_plan(plan: ExecutionPlan) -> dict[str, Any]:
    ordered_steps = topo_sort_steps(plan.steps)
    return {
        "plan_schema_version": plan.plan_schema_version,
        "dataset_id": plan.dataset_id,
        "dataset_version_id": plan.dataset_version_id,
        "steps": [
            {
                "step_id": s.step_id,
                "op": s.op,
                "params": s.params,
                "input": s.input.model_dump(mode="json"),
                "depends_on": sorted(s.depends_on),
                "output_name": s.output_name,
                "on_empty": s.on_empty,
            }
            for s in ordered_steps
        ],
        "outputs": [
            {"name": o.name, "from_step": o.from_step, "role": o.role}
            for o in sorted(plan.outputs, key=lambda x: (x.name, x.from_step))
        ],
        "deterministic_config": plan.deterministic_config.model_dump(mode="json"),
        "resource_limits": plan.resource_limits.model_dump(mode="json"),
    }


def plan_cache_key(
    plan: ExecutionPlan,
    ingest_checksum: str,
    engine_version: str = ENGINE_VERSION,
) -> str:
    payload = {
        "dataset_version_id": plan.dataset_version_id,
        "ingest_checksum": ingest_checksum,
        "canonical_plan": canonicalize_plan(plan),
        "deterministic_config_hash": sha256_hex(
            canonical_json(plan.deterministic_config.model_dump(mode="json"))
        ),
        "engine_version": engine_version,
        "plan_schema_version": PLAN_SCHEMA_VERSION,
    }
    return sha256_hex(canonical_json(payload))
