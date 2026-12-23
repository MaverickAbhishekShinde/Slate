from __future__ import annotations

import pytest

from slate_analytics.models.plan import (
    DatasetInputRef,
    ExecutionPlan,
    ExecutionStep,
    OutputDecl,
    StepInputRef,
)
from slate_analytics.service.analytics_service import execute_plan


def test_time_bucket_and_rank_and_share(weather_dataset) -> None:
    resolver, snap = weather_dataset
    plan = ExecutionPlan(
        plan_id="p_p2",
        dataset_id=snap.dataset_id,
        dataset_version_id=snap.dataset_version_id,
        steps=[
            ExecutionStep(
                step_id="s1",
                op="time_bucket",
                params={"column": "observed_at", "grain": "month", "output_column": "month"},
                input=DatasetInputRef(),
                output_name="bucketed",
            ),
            ExecutionStep(
                step_id="s2",
                op="aggregate",
                params={
                    "group_keys": ["month"],
                    "aggregations": [{"fn": "sum", "column": "rain_mm", "alias": "total_rain"}],
                },
                input=StepInputRef(step_id="s1"),
                depends_on=["s1"],
                output_name="monthly",
            ),
            ExecutionStep(
                step_id="s3",
                op="share",
                params={"value_column": "total_rain", "share_column": "rain_share", "as_percent": True},
                input=StepInputRef(step_id="s2"),
                depends_on=["s2"],
                output_name="shared",
            ),
            ExecutionStep(
                step_id="s4",
                op="rank",
                params={"order_by": [{"column": "total_rain", "direction": "desc"}], "rank_column": "rnk"},
                input=StepInputRef(step_id="s3"),
                depends_on=["s3"],
                output_name="ranked",
            ),
        ],
        outputs=[OutputDecl(name="ranked", from_step="s4")],
    )
    resp = execute_plan(plan, resolver)
    r = resp.results[0]
    assert r.row_count == 3
    # Jan: 60, Feb: 30, Mar: 60 -> sum = 150
    total_share = sum(row["rain_share"] for row in r.preview_rows)
    assert total_share == pytest.approx(100.0)
    assert r.preview_rows[0]["rnk"] == 1
    assert r.preview_rows[1]["rnk"] == 1  # dense rank tie
    assert r.preview_rows[2]["rnk"] == 2


def test_compare_and_change(weather_dataset) -> None:
    resolver, snap = weather_dataset
    plan = ExecutionPlan(
        plan_id="p_cmp",
        dataset_id=snap.dataset_id,
        dataset_version_id=snap.dataset_version_id,
        steps=[
            ExecutionStep(
                step_id="s1",
                op="compare",
                params={
                    "left": {"column": "region", "equals": "North"},
                    "right": {"column": "region", "equals": "South"},
                    "align_keys": [],
                    "metrics": [{"column": "temp_c", "fn": "mean", "alias": "temp"}],
                    "change_mode": "relative",
                },
                input=DatasetInputRef(),
                output_name="cmp",
            ),
            ExecutionStep(
                step_id="s2",
                op="change",
                params={
                    "baseline_column": "temp_left",
                    "current_column": "temp_right",
                    "mode": "relative",
                    "output_column": "rel_check",
                },
                input=StepInputRef(step_id="s1"),
                depends_on=["s1"],
                output_name="chg",
            ),
        ],
        outputs=[OutputDecl(name="chg", from_step="s2")],
    )
    resp = execute_plan(plan, resolver)
    row = resp.results[0].preview_rows[0]
    # North mean: (10+12+14)/3 = 12, South mean: (20+22+24)/3 = 22
    assert row["temp_left"] == pytest.approx(12.0)
    assert row["temp_right"] == pytest.approx(22.0)
    assert row["temp_delta"] == pytest.approx(10.0)
    assert row["rel_check"] == pytest.approx(10.0 / 12.0)


def test_phase3_ops_all(weather_dataset) -> None:
    resolver, snap = weather_dataset
    plan = ExecutionPlan(
        plan_id="p_p3",
        dataset_id=snap.dataset_id,
        dataset_version_id=snap.dataset_version_id,
        steps=[
            ExecutionStep(
                step_id="d1",
                op="distribution",
                params={"column": "temp_c", "kind": "histogram", "max_bins": 5},
                input=DatasetInputRef(),
                output_name="hist",
            ),
            ExecutionStep(
                step_id="d2",
                op="distribution",
                params={"column": "region", "kind": "value_counts"},
                input=DatasetInputRef(),
                output_name="vc",
            ),
            ExecutionStep(
                step_id="p1",
                op="percentile",
                params={"column": "temp_c", "probs": [0.5, 0.9]},
                input=DatasetInputRef(),
                output_name="pct",
            ),
            ExecutionStep(
                step_id="c1",
                op="correlation",
                params={"columns": ["temp_c", "rain_mm"], "min_n": 3},
                input=DatasetInputRef(),
                output_name="corr",
            ),
            ExecutionStep(
                step_id="a1",
                op="anomaly_score",
                params={"column": "temp_c", "method": "both"},
                input=DatasetInputRef(),
                output_name="anom",
            ),
            ExecutionStep(
                step_id="desc",
                op="describe",
                params={"columns": ["temp_c", "region"]},
                input=DatasetInputRef(),
                output_name="summary",
            ),
        ],
        outputs=[
            OutputDecl(name="hist", from_step="d1"),
            OutputDecl(name="vc", from_step="d2"),
            OutputDecl(name="pct", from_step="p1"),
            OutputDecl(name="corr", from_step="c1"),
            OutputDecl(name="anom", from_step="a1"),
            OutputDecl(name="summary", from_step="desc"),
        ],
    )
    resp = execute_plan(plan, resolver)
    by_name = {r.output_name: r for r in resp.results}

    assert sum(row["count"] for row in by_name["hist"].preview_rows) == 6
    assert by_name["vc"].row_count == 2
    assert by_name["pct"].preview_rows[0]["p50"] == pytest.approx(17.0)
    assert by_name["corr"].stats_notes["correlation_is_not_causation"] is True
    assert by_name["corr"].preview_rows[0]["coefficient"] < -0.5
    assert "non_gaussian_caution" in by_name["anom"].reliability.flags
    assert by_name["summary"].row_count == 2
