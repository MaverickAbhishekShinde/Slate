from __future__ import annotations

from decimal import Decimal

import pytest

from slate_analytics.models.plan import (
    DatasetInputRef,
    DeterministicConfig,
    ExecutionPlan,
    ExecutionStep,
    OutputDecl,
    StepInputRef,
)
from slate_analytics.ports.cache import InMemoryResultCache
from slate_analytics.ports.result_store import InMemoryResultStore
from slate_analytics.service.analytics_service import execute_plan


def test_phase1_pipeline_golden(weather_dataset) -> None:
    resolver, snap = weather_dataset
    store = InMemoryResultStore()
    cache = InMemoryResultCache()

    plan = ExecutionPlan(
        plan_id="p_golden_1",
        dataset_id=snap.dataset_id,
        dataset_version_id=snap.dataset_version_id,
        intent="Compute mean temp and total decimal amount per region (exclude dry heat)",
        deterministic_config=DeterministicConfig(duckdb_threads=1),
        steps=[
            ExecutionStep(
                step_id="s1",
                op="filter",
                params={
                    "predicate": {
                        "op": "gt",
                        "left": "rain_mm",
                        "right": 0,
                    }
                },
                input=DatasetInputRef(),
                output_name="filtered",
            ),
            ExecutionStep(
                step_id="s2",
                op="derive",
                params={
                    "columns": [
                        {
                            "name": "temp_per_rain",
                            "expr": {
                                "kind": "div",
                                "left": {"kind": "col", "name": "temp_c"},
                                "right": {"kind": "col", "name": "rain_mm"},
                            },
                        },
                        {
                            "name": "amount_x2",
                            "expr": {
                                "kind": "mul",
                                "left": {"kind": "col", "name": "amount_dec"},
                                "right": {"kind": "literal", "value": 2, "value_type": "integer"},
                            },
                        },
                    ]
                },
                input=StepInputRef(step_id="s1"),
                depends_on=["s1"],
                output_name="derived",
            ),
            ExecutionStep(
                step_id="s3",
                op="aggregate",
                params={
                    "group_keys": ["region"],
                    "aggregations": [
                        {"fn": "count_rows", "alias": "n_rows"},
                        {"fn": "mean", "column": "temp_c", "alias": "avg_temp"},
                        {"fn": "sum", "column": "amount_dec", "alias": "sum_dec"},
                        {"fn": "sum", "column": "amount_x2", "alias": "sum_dec_x2"},
                    ],
                },
                input=StepInputRef(step_id="s2"),
                depends_on=["s2"],
                output_name="agg",
            ),
            ExecutionStep(
                step_id="s4",
                op="sort",
                params={"keys": [{"column": "avg_temp", "direction": "desc"}]},
                input=StepInputRef(step_id="s3"),
                depends_on=["s3"],
                output_name="sorted",
            ),
            ExecutionStep(
                step_id="s5",
                op="limit",
                params={"n": 10},
                input=StepInputRef(step_id="s4"),
                depends_on=["s4"],
                output_name="final",
            ),
        ],
        outputs=[OutputDecl(name="final", from_step="s5", role="primary")],
    )

    resp1 = execute_plan(plan, resolver, result_store=store, cache=cache)
    assert len(resp1.results) == 1
    r = resp1.results[0]
    assert r.row_count == 2
    assert r.provenance is not None
    assert r.provenance.plan_id == "p_golden_1"
    assert r.provenance.ingest_checksum == snap.ingest_checksum

    # South: rows with rain_mm 10 and 20 -> temp (20+24)/2 = 22.0, dec = 30.00 + 60.50 = 90.50
    south = r.preview_rows[0]
    assert south["region"] == "South"
    assert south["n_rows"] == 2
    assert south["avg_temp"] == pytest.approx(22.0)
    assert Decimal(south["sum_dec"]) == Decimal("90.50")
    assert Decimal(south["sum_dec_x2"]) == Decimal("181.00")

    # North: rows with rain_mm 50, 30, 40 -> temp (10+12+14)/3 = 12.0, dec = 10.50+20.25+50.00 = 80.75
    north = r.preview_rows[1]
    assert north["region"] == "North"
    assert north["n_rows"] == 3
    assert north["avg_temp"] == pytest.approx(12.0)
    assert Decimal(north["sum_dec"]) == Decimal("80.75")

    # Decimal logical type preserved
    col_types = {c.name: c.logical_type for c in r.schema_}
    assert col_types["sum_dec"] == "decimal"
    assert col_types["sum_dec_x2"] == "decimal"

    # Re-run hits cache and preserves content_hash
    resp2 = execute_plan(plan, resolver, result_store=store, cache=cache)
    assert resp2.cache_hits["final"] is True
    assert resp2.results[0].content_hash == r.content_hash

    # Result saved in store
    assert store.get(r.result_id) is not None


def test_divide_by_zero_returns_null_with_warning(weather_dataset) -> None:
    resolver, snap = weather_dataset
    plan = ExecutionPlan(
        plan_id="p_div0",
        dataset_id=snap.dataset_id,
        dataset_version_id=snap.dataset_version_id,
        steps=[
            ExecutionStep(
                step_id="s1",
                op="derive",
                params={
                    "columns": [
                        {
                            "name": "ratio",
                            "expr": {
                                "kind": "div",
                                "left": {"kind": "col", "name": "temp_c"},
                                "right": {"kind": "col", "name": "rain_mm"},
                            },
                        }
                    ]
                },
                input=DatasetInputRef(),
                output_name="out",
            )
        ],
        outputs=[OutputDecl(name="out", from_step="s1")],
    )
    resp = execute_plan(plan, resolver)
    r = resp.results[0]
    assert r.status == "success_with_warnings"
    assert any(w.code == "division_null_safe" for w in r.warnings)
    zero_row = [row for row in r.preview_rows if row["rain_mm"] == 0.0][0]
    assert zero_row["ratio"] is None
