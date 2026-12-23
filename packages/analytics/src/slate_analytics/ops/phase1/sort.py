from __future__ import annotations

from typing import Any

from slate_analytics.compiler.duckdb_sql import quote_ident
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import RelationSchema
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition


def validate_sort(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    keys = params.get("keys")
    if not isinstance(keys, list) or len(keys) == 0:
        return [
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="sort requires a non-empty 'keys' list",
                user_message="Sort step must specify at least one column.",
                path=f"{path}.keys",
            )
        ]
    for idx, k in enumerate(keys):
        if not isinstance(k, dict):
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message="Each sort key must be an object with 'column' and 'direction'",
                    user_message="Invalid sort key.",
                    path=f"{path}.keys[{idx}]",
                )
            )
            continue
        col = k.get("column")
        direction = k.get("direction", "asc")
        if not col or not schema.has_column(col):
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"Sort column '{col}' not found in input schema",
                    user_message=f"Cannot sort by '{col}' because it does not exist.",
                    path=f"{path}.keys[{idx}].column",
                    fix_hint=f"Available columns: {', '.join(schema.column_names())}",
                )
            )
        if direction not in ("asc", "desc"):
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Sort direction must be 'asc' or 'desc', got '{direction}'",
                    user_message="Sort direction must be ascending or descending.",
                    path=f"{path}.keys[{idx}].direction",
                )
            )
    return errors


def schema_sort(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    return schema.model_copy(deep=True)


def compile_sort(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    nulls_sql = "NULLS FIRST" if ctx.deterministic_config.null_ordering == "first" else "NULLS LAST"
    order_parts: list[str] = []
    for k in step.params["keys"]:
        col = quote_ident(k["column"])
        direction = "DESC" if k.get("direction", "asc") == "desc" else "ASC"
        order_parts.append(f"{col} {direction} {nulls_sql}")
    # Deterministic tie-breaker per spec §19.2
    tie_cols = ", ".join(quote_ident(c.name) for c in ctx.input_schema.columns)
    order_parts.append(f"HASH({tie_cols}) ASC")
    sql = f"SELECT * FROM {quote_ident(input_view)} ORDER BY {', '.join(order_parts)}"
    return CompiledStep(sql=sql, params=[], output_schema=schema_sort(step.params, ctx.input_schema))


SORT_OP = OpDefinition(
    opcode="sort",
    implemented=True,
    validate_params=validate_sort,
    output_schema=schema_sort,
    compile=compile_sort,
    description="Sorts rows deterministically with a row_hash tie-breaker.",
)
