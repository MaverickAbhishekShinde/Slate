from __future__ import annotations

from typing import Any

from slate_analytics.models.errors import ValidationError
from slate_analytics.models.types import RelationSchema
from slate_analytics.ops.definition import OpDefinition
from slate_analytics.ops.registry import OpRegistry

STUB_OPCODES: list[tuple[str, str]] = [
    ("covariance", "Future SHOULD op: pairwise covariance."),
    ("concentration", "Future SHOULD op: HHI or Gini concentration index."),
    ("rolling_aggregate", "Future SHOULD op: moving window aggregation."),
    ("change_point_hint", "Future SHOULD op: adjacent period mean-shift heuristic."),
]


def _noop_validate(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    return []


def _noop_schema(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    return schema


def register_stub_ops(registry: OpRegistry) -> None:
    for opcode, desc in STUB_OPCODES:
        registry.register(
            OpDefinition(
                opcode=opcode,
                implemented=False,
                validate_params=_noop_validate,
                output_schema=_noop_schema,
                compile=None,
                description=desc,
            )
        )
