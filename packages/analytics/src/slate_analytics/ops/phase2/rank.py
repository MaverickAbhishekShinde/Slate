from __future__ import annotations

from typing import Any

from slate_analytics.compiler.duckdb_sql import ParameterBag, quote_ident
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import RelationSchema
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition


def validate_rank(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    order_by = params.get("order_by")
    if not isinstance(order_by, list) or len(order_by) == 0:
        return [
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="rank requires non-empty 'order_by' list",
                user_message="Rank step must specify at least one ordering column.",
                path=f"{path}.order_by",
            )
        ]
    for idx, k in enumerate(order_by):
        col = k.get("column") if isinstance(k, dict) else None
        direction = k.get("direction", "desc") if isinstance(k, dict) else None
        if not col or not schema.has_column(col):
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"Rank order_by column '{col}' not found",
                    user_message=f"Column '{col}' does not exist.",
                    path=f"{path}.order_by[{idx}].column",
                )
            )
        if direction not in ("asc", "desc"):
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Rank direction must be 'asc' or 'desc', got '{direction}'",
                    user_message="Rank direction must be ascending or descending.",
                    path=f"{path}.order_by[{idx}].direction",
                )
            )
    partition_by = params.get("partition_by") or []
    for idx, p in enumerate(partition_by):
        if not schema.has_column(p):
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"Rank partition_by column '{p}' not found",
                    user_message=f"Column '{p}' does not exist.",
                    path=f"{path}.partition_by[{idx}]",
                )
            )
    method = params.get("method", "dense")
    if method not in ("dense", "row_number"):
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message=f"Rank method must be 'dense' or 'row_number', got '{method}'",
                user_message="Rank method must be 'dense' or 'row_number'.",
                path=f"{path}.method",
            )
        )
    if not params.get("rank_column"):
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="rank requires 'rank_column'",
                user_message="Rank output column name is required.",
                path=f"{path}.rank_column",
            )
        )
    return errors


def schema_rank(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    return schema.with_column(params["rank_column"], "integer")


def compile_rank(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    rank_col = step.params["rank_column"]
    method = step.params.get("method", "dense")
    fn_sql = "DENSE_RANK()" if method == "dense" else "ROW_NUMBER()"
    nulls_sql = "NULLS FIRST" if ctx.deterministic_config.null_ordering == "first" else "NULLS LAST"

    order_parts = []
    for k in step.params["order_by"]:
        direction = "DESC" if k.get("direction", "desc") == "desc" else "ASC"
        order_parts.append(f"{quote_ident(k['column'])} {direction} {nulls_sql}")
    if method == "row_number":
        tie_cols = ", ".join(quote_ident(c.name) for c in ctx.input_schema.columns)
        order_parts.append(f"HASH({tie_cols}) ASC")

    partition_by = step.params.get("partition_by") or []
    part_clause = (
        f"PARTITION BY {', '.join(quote_ident(p) for p in partition_by)} " if partition_by else ""
    )
    win = f"{fn_sql} OVER ({part_clause}ORDER BY {', '.join(order_parts)})"
    cols = [quote_ident(c.name) for c in ctx.input_schema.columns if c.name != rank_col]
    cols.append(f"CAST({win} AS BIGINT) AS {quote_ident(rank_col)}")
    sql = f"SELECT {', '.join(cols)} FROM {quote_ident(input_view)} ORDER BY {quote_ident(rank_col)} ASC"
    return CompiledStep(sql=sql, params=[], output_schema=schema_rank(step.params, ctx.input_schema))


RANK_OP = OpDefinition(
    opcode="rank",
    implemented=True,
    validate_params=validate_rank,
    output_schema=schema_rank,
    compile=compile_rank,
    description="Adds ordinal window rank (dense or row_number) with optional partitioning.",
)
