from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class DeterministicConfig(BaseModel):
    timezone: str = "UTC"
    week_start: Literal["monday", "sunday"] = "monday"
    null_ordering: Literal["first", "last"] = "last"
    float_mode: Literal["standard"] = "standard"
    tie_breaker: Literal["row_hash"] = "row_hash"
    duckdb_threads: int = Field(default=1, ge=1, le=32)


class ResourceLimits(BaseModel):
    max_rows_scanned: int = Field(default=10_000_000, gt=0)
    max_result_rows: int = Field(default=10_000, gt=0)
    max_groups: int = Field(default=50_000, gt=0)
    max_bins: int = Field(default=100, gt=0)
    max_category_values: int = Field(default=50, gt=0)
    timeout_ms: int = Field(default=60_000, gt=0)
    max_memory_mb: int = Field(default=1024, gt=0)


DEFAULT_CEILINGS = ResourceLimits()
