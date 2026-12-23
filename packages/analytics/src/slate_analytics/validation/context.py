from __future__ import annotations

from dataclasses import dataclass, field

from slate_analytics.models.catalog import DatasetCatalogSnapshot
from slate_analytics.models.errors import ValidationError
from slate_analytics.models.plan import ExecutionPlan, ExecutionStep
from slate_analytics.models.types import RelationSchema


@dataclass
class ValidationResult:
    valid: bool
    errors: list[ValidationError] = field(default_factory=list)
    ordered_steps: list[ExecutionStep] = field(default_factory=list)
    step_schemas: dict[str, RelationSchema] = field(default_factory=dict)
    step_input_schemas: dict[str, RelationSchema] = field(default_factory=dict)
    catalog: DatasetCatalogSnapshot | None = None


@dataclass
class ValidationContext:
    plan: ExecutionPlan
    catalog: DatasetCatalogSnapshot | None = None
    ordered_steps: list[ExecutionStep] = field(default_factory=list)
    step_schemas: dict[str, RelationSchema] = field(default_factory=dict)
    step_input_schemas: dict[str, RelationSchema] = field(default_factory=dict)
    errors: list[ValidationError] = field(default_factory=list)
