from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Union
from pydantic import BaseModel, Field

from slate_analytics.models.config import DeterministicConfig, ResourceLimits
from slate_analytics.version import PLAN_SCHEMA_VERSION

OpCode = Literal[
    "select",
    "filter",
    "derive",
    "aggregate",
    "sort",
    "limit",
    "rank",
    "share",
    "change",
    "compare",
    "time_bucket",
    "distribution",
    "percentile",
    "correlation",
    "anomaly_score",
    "describe",
    # SHOULD / future stubs
    "covariance",
    "concentration",
    "rolling_aggregate",
    "change_point_hint",
]


class DatasetInputRef(BaseModel):
    type: Literal["dataset"] = "dataset"


class StepInputRef(BaseModel):
    type: Literal["step"] = "step"
    step_id: str = Field(..., min_length=1)


InputRef = Union[DatasetInputRef, StepInputRef]


class ShapeHint(BaseModel):
    expected_rows: str | None = None
    expected_columns: list[str] | None = None


class ExecutionStep(BaseModel):
    step_id: str = Field(..., min_length=1)
    op: OpCode
    params: dict[str, Any] = Field(default_factory=dict)
    input: InputRef
    depends_on: list[str] = Field(default_factory=list)
    output_name: str = Field(..., min_length=1)
    expected_shape: ShapeHint | None = None
    on_empty: Literal["fail", "succeed_empty", "warn"] = "warn"


class OutputDecl(BaseModel):
    name: str = Field(..., min_length=1)
    from_step: str = Field(..., min_length=1)
    role: Literal["primary", "diagnostic", "viz", "discovery"] = "primary"


class PlanProvenance(BaseModel):
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    planner_prompt_version: str | None = None
    planner_model: str | None = None
    knowledge_version_id: str | None = None
    request_id: str | None = None


class ExecutionPlan(BaseModel):
    plan_id: str = Field(..., min_length=1)
    plan_schema_version: Literal["slate-analytics-1"] = PLAN_SCHEMA_VERSION  # type: ignore[assignment]
    investigation_id: str | None = None
    dataset_id: str = Field(..., min_length=1)
    dataset_version_id: str = Field(..., min_length=1)
    intent: str = ""
    assumptions: list[str] = Field(default_factory=list)
    steps: list[ExecutionStep] = Field(..., min_length=1)
    outputs: list[OutputDecl] = Field(..., min_length=1)
    resource_limits: ResourceLimits = Field(default_factory=ResourceLimits)
    deterministic_config: DeterministicConfig = Field(default_factory=DeterministicConfig)
    provenance: PlanProvenance = Field(default_factory=PlanProvenance)
