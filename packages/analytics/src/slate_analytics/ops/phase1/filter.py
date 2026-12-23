from __future__ import annotations

from typing import Any
from pydantic import TypeAdapter, ValidationError as PydanticValidationError

from slate_analytics.compiler.duckdb_sql import ParameterBag, quote_ident
from slate_analytics.compiler.expr_lower import lower_predicate
from slate_analytics.expr.typecheck import validate_predicate
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.expr import Predicate
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import RelationSchema
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition

_PRED_ADAPTER: TypeAdapter[Predicate] = TypeAdapter(Predicate)


def validate_filter(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    raw_pred = params.get("predicate")
    if raw_pred is None:
        return [
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="filter requires a 'predicate' object",
                user_message="Filter step is missing a condition.",
                path=f"{path}.predicate",
            )
        ]
    try:
        pred = _PRED_ADAPTER.validate_python(raw_pred)
    except PydanticValidationError as exc:
        return [
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message=f"Invalid predicate AST: {exc}",
                user_message="Filter condition format is invalid.",
                path=f"{path}.predicate",
            )
        ]
    return validate_predicate(pred, schema, f"{path}.predicate")


def schema_filter(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    return schema.model_copy(deep=True)


def compile_filter(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    pred = _PRED_ADAPTER.validate_python(step.params["predicate"])
    bag = ParameterBag()
    where_sql = lower_predicate(pred, bag, ctx.deterministic_config)
    sql = f"SELECT * FROM {quote_ident(input_view)} WHERE {where_sql}"
    return CompiledStep(sql=sql, params=bag.values, output_schema=schema_filter(step.params, ctx.input_schema))


FILTER_OP = OpDefinition(
    opcode="filter",
    implemented=True,
    validate_params=validate_filter,
    output_schema=schema_filter,
    compile=compile_filter,
    description="Filters rows using the allowlisted Predicate AST.",
)
