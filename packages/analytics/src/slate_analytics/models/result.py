from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, Field

from slate_analytics.models.types import ColumnSchema

ReliabilityFlag = Literal[
    "small_n",
    "high_missing",
    "outlier_sensitive",
    "multiple_comparisons_risk",
    "unstable_estimate",
    "non_gaussian_caution",
    "alignment_incomplete",
    "zero_universe_sum",
]


class WarningItem(BaseModel):
    code: str
    message: str
    column: str | None = None


class ReliabilityInfo(BaseModel):
    n: int | None = None
    missing_rate: float | None = None
    flags: list[ReliabilityFlag] = Field(default_factory=list)


class DataRef(BaseModel):
    inline: bool = True
    artifact_uri: str | None = None
    preview_max: int = 500


class ExecutionMeta(BaseModel):
    engine: Literal["duckdb"] = "duckdb"
    engine_version: str
    duration_ms: float
    rows_scanned: int | None = None
    deterministic_config_hash: str


class ProvenanceInfo(BaseModel):
    plan_id: str
    step_id: str
    dataset_id: str
    dataset_version_id: str
    ingest_checksum: str
    content_hash: str
    planner_prompt_version: str | None = None
    planner_model: str | None = None
    knowledge_version_id: str | None = None


class VerifiedResult(BaseModel):
    result_id: str
    plan_id: str
    step_id: str
    output_name: str
    dataset_version_id: str
    status: Literal["success", "success_with_warnings", "empty"]
    schema_: list[ColumnSchema] = Field(..., alias="schema")
    preview_rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int
    data_ref: DataRef = Field(default_factory=DataRef)
    metrics_digest: dict[str, Any] | None = None
    warnings: list[WarningItem] = Field(default_factory=list)
    reliability: ReliabilityInfo = Field(default_factory=ReliabilityInfo)
    stats_notes: dict[str, Any] = Field(default_factory=dict)
    execution: ExecutionMeta
    content_hash: str
    provenance: ProvenanceInfo | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = {"populate_by_name": True}


class ExecutePlanResponse(BaseModel):
    plan_id: str
    dataset_version_id: str
    results: list[VerifiedResult] = Field(default_factory=list)
    cache_hits: dict[str, bool] = Field(default_factory=dict)
    total_duration_ms: float = 0.0
