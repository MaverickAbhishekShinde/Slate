from __future__ import annotations

from typing import Any

from slate_analytics.compiler.duckdb_sql import ParameterBag, quote_ident
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import RelationSchema
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition


def validate_limit(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    n = params.get("n")
    offset = params.get("offset", 0)
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="limit 'n' must be a positive integer",
                user_message="Row limit must be a positive whole number.",
                path=f"{path}.n",
            )
        )
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="limit 'offset' must be a non-negative integer",
                user_message="Offset must be zero or a positive whole number.",
                path=f"{path}.offset",
            )
        )
    return errors


def schema_limit(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    return schema.model_copy(deep=True)


def compile_limit(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    bag = ParameterBag()
    n = min(step.params["n"], ctx.resource_limits.max_result_rows)
    offset = step.params.get("offset", 0)
    n_ph = bag.add(n)
    if offset > 0:
        off_ph = bag.add(offset)
        sql = f"SELECT * FROM {quote_ident(input_view)} LIMIT {n_ph} OFFSET {off_ph}"
    else:
        sql = f"SELECT * FROM {quote_ident(input_view)} LIMIT {n_ph}"
    return CompiledStep(sql=sql, params=bag.values, output_schema=schema_limit(step.params, ctx.input_schema))


LIMIT_OP = OpDefinition(
    opcode="limit",
    implemented=True,
    validate_params=validate_limit,
    output_schema=schema_limit,
    compile=compile_limit,
    description="Truncates output to n rows with optional offset.",
)
