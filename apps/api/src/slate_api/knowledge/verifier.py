from __future__ import annotations

from typing import Any
from slate_analytics import (
    ColumnCatalogEntry,
    DatasetCatalogSnapshot,
    ExecutionPlan,
    ExecutionStep,
    LocalDatasetResolver,
    OutputDecl,
    execute_plan,
)
from slate_analytics.models.plan import DatasetInputRef


def verify_proposed_formulas(
    knowledge: dict[str, Any],
    catalog: DatasetCatalogSnapshot,
    resolver: LocalDatasetResolver,
) -> dict[str, Any]:
    """Verify AI-proposed formulas and relationships against DuckDB; discard failures."""
    verified_formulas: list[dict[str, Any]] = []
    discarded_formulas: list[dict[str, Any]] = []
    col_names = {c.name for c in catalog.columns}
    col_types = {c.name: c.logical_type for c in catalog.columns}

    for f in knowledge.get("candidate_formulas") or []:
        name = f.get("name", "derived")
        lhs = f.get("left")
        rhs = f.get("right")
        op = f.get("op")
        if op not in ("add", "sub", "mul", "div") or lhs not in col_names or rhs not in col_names:
            discarded_formulas.append({**f, "reason": "Referenced column missing or invalid op."})
            continue
        if col_types.get(lhs) not in ("integer", "float", "decimal") or col_types.get(rhs) not in ("integer", "float", "decimal"):
            discarded_formulas.append({**f, "reason": "Non-numeric operands."})
            continue
        try:
            plan = ExecutionPlan(
                plan_id=f"verify_formula_{name}",
                dataset_id=catalog.dataset_id,
                dataset_version_id=catalog.dataset_version_id,
                intent=f"Verify formula {name} = {lhs} {op} {rhs}",
                steps=[
                    ExecutionStep(
                        step_id="s1",
                        op="derive",
                        params={
                            "columns": [
                                {
                                    "name": name,
                                    "expr": {
                                        "kind": op,
                                        "left": {"kind": "col", "name": lhs},
                                        "right": {"kind": "col", "name": rhs},
                                    },
                                }
                            ]
                        },
                        input=DatasetInputRef(),
                        output_name="out",
                    )
                ],
                outputs=[OutputDecl(name="out", from_step="s1", role="diagnostic")],
            )
            resp = execute_plan(plan, resolver)
            rows = resp.results[0].preview_rows
            non_null = sum(1 for r in rows if r.get(name) is not None)
            if non_null > 0:
                verified_formulas.append({**f, "verified": True, "non_null_sample": non_null})
            else:
                discarded_formulas.append({**f, "reason": "Formula evaluated to all nulls."})
        except Exception as exc:
            discarded_formulas.append({**f, "reason": str(exc)})

    updated = dict(knowledge)
    updated["verified_formulas"] = verified_formulas
    updated["discarded_formulas"] = discarded_formulas
    return updated
