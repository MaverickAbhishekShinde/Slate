from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from slate_analytics.models.config import DeterministicConfig, ResourceLimits
from slate_analytics.models.errors import ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import RelationSchema


@dataclass
class CompiledStep:
    sql: str
    params: list[Any] = field(default_factory=list)
    output_schema: RelationSchema = field(default_factory=RelationSchema)
    warnings: list[dict[str, str | None]] = field(default_factory=list)
    stats_notes: dict[str, Any] = field(default_factory=dict)


@dataclass
class CompileContext:
    deterministic_config: DeterministicConfig
    resource_limits: ResourceLimits
    input_schema: RelationSchema
    input_view: str
    step_id: str
    output_name: str


@dataclass
class OpDefinition:
    opcode: str
    implemented: bool
    validate_params: Callable[[dict[str, Any], RelationSchema, str], list[ValidationError]]
    output_schema: Callable[[dict[str, Any], RelationSchema], RelationSchema]
    compile: Callable[[ExecutionStep, str, CompileContext], CompiledStep] | None = None
    description: str = ""
