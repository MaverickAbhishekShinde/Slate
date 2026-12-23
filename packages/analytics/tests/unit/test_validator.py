from __future__ import annotations

import pytest

from slate_analytics.models.config import ResourceLimits
from slate_analytics.models.errors import ErrorCode, SlateAnalyticsError
from slate_analytics.models.plan import (
    DatasetInputRef,
    ExecutionPlan,
    ExecutionStep,
    OutputDecl,
    StepInputRef,
)
from slate_analytics.service.analytics_service import execute_plan, validate_plan


def test_reject_missing_column(weather_dataset) -> None:
    resolver, _ = weather_dataset
    plan = ExecutionPlan(
        plan_id="p_bad_col",
        dataset_id="ds_weather",
        dataset_version_id="v1",
        steps=[
            ExecutionStep(
                step_id="s1",
                op="select",
                params={"columns": [{"name": "nonexistent"}]},
                input=DatasetInputRef(),
                output_name="out",
            )
        ],
        outputs=[OutputDecl(name="out", from_step="s1")],
    )
    vr = validate_plan(plan, resolver)
    assert not vr.valid
    assert vr.errors[0].code == ErrorCode.COLUMN_NOT_FOUND

    with pytest.raises(SlateAnalyticsError) as exc_info:
        execute_plan(plan, resolver)
    assert exc_info.value.code == ErrorCode.COLUMN_NOT_FOUND


def test_reject_cycle_in_dag(weather_dataset) -> None:
    resolver, _ = weather_dataset
    plan = ExecutionPlan(
        plan_id="p_cycle",
        dataset_id="ds_weather",
        dataset_version_id="v1",
        steps=[
            ExecutionStep(
                step_id="s1",
                op="select",
                params={"columns": [{"name": "temp_c"}]},
                input=StepInputRef(step_id="s2"),
                depends_on=["s2"],
                output_name="a",
            ),
            ExecutionStep(
                step_id="s2",
                op="select",
                params={"columns": [{"name": "temp_c"}]},
                input=StepInputRef(step_id="s1"),
                depends_on=["s1"],
                output_name="b",
            ),
        ],
        outputs=[OutputDecl(name="b", from_step="s2")],
    )
    vr = validate_plan(plan, resolver)
    assert not vr.valid
    assert "cycle" in vr.errors[0].message.lower()


def test_reject_stub_opcode(weather_dataset) -> None:
    resolver, _ = weather_dataset
    plan = ExecutionPlan(
        plan_id="p_stub",
        dataset_id="ds_weather",
        dataset_version_id="v1",
        steps=[
            ExecutionStep(
                step_id="s1",
                op="covariance",
                params={},
                input=DatasetInputRef(),
                output_name="out",
            )
        ],
        outputs=[OutputDecl(name="out", from_step="s1")],
    )
    vr = validate_plan(plan, resolver)
    assert not vr.valid
    assert "stub" in vr.errors[0].message.lower()


def test_reject_resource_limit_breach(weather_dataset) -> None:
    resolver, _ = weather_dataset
    plan = ExecutionPlan(
        plan_id="p_limit",
        dataset_id="ds_weather",
        dataset_version_id="v1",
        resource_limits=ResourceLimits(max_result_rows=999_999),
        steps=[
            ExecutionStep(
                step_id="s1",
                op="select",
                params={"columns": [{"name": "temp_c"}]},
                input=DatasetInputRef(),
                output_name="out",
            )
        ],
        outputs=[OutputDecl(name="out", from_step="s1")],
    )
    vr = validate_plan(plan, resolver)
    assert not vr.valid
    assert vr.errors[0].code == ErrorCode.RESOURCE_LIMIT


def test_reject_numeric_agg_on_string(weather_dataset) -> None:
    resolver, _ = weather_dataset
    plan = ExecutionPlan(
        plan_id="p_type",
        dataset_id="ds_weather",
        dataset_version_id="v1",
        steps=[
            ExecutionStep(
                step_id="s1",
                op="aggregate",
                params={
                    "group_keys": ["region"],
                    "aggregations": [{"fn": "sum", "column": "note", "alias": "bad"}],
                },
                input=DatasetInputRef(),
                output_name="out",
            )
        ],
        outputs=[OutputDecl(name="out", from_step="s1")],
    )
    vr = validate_plan(plan, resolver)
    assert not vr.valid
    assert vr.errors[0].code == ErrorCode.TYPE_MISMATCH
