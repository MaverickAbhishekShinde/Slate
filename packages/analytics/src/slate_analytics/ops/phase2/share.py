from __future__ import annotations

from typing import Any

from slate_analytics.compiler.duckdb_sql import quote_ident
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import RelationSchema, is_numeric
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition


def validate_share(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    val_col = params.get("value_column")
    share_col = params.get("share_column")
    if not val_col or not schema.has_column(val_col):
        errors.append(
            ValidationError(
                code=ErrorCode.COLUMN_NOT_FOUND,
                message=f"share value_column '{val_col}' not found",
                user_message=f"Column '{val_col}' does not exist.",
                path=f"{path}.value_column",
            )
        )
    else:
        t = schema.get_type(val_col)
        if t is None or not is_numeric(t):
            errors.append(
                ValidationError(
                    code=ErrorCode.TYPE_MISMATCH,
                    message=f"share requires numeric column, got {t}",
                    user_message=f"Column '{val_col}' must be numeric to calculate share.",
                    path=f"{path}.value_column",
                )
            )
    if not share_col or not isinstance(share_col, str):
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="share requires 'share_column'",
                user_message="Share output column name is required.",
                path=f"{path}.share_column",
            )
        )
    for idx, p in enumerate(params.get("partition_by") or []):
        if not schema.has_column(p):
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"share partition_by column '{p}' not found",
                    user_message=f"Column '{p}' does not exist.",
                    path=f"{path}.partition_by[{idx}]",
                )
            )
    return errors


def schema_share(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    return schema.with_column(params["share_column"], "float")


def compile_share(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    val_col = quote_ident(step.params["value_column"])
    share_col = step.params["share_column"]
    as_percent = bool(step.params.get("as_percent", False))
    partition_by = step.params.get("partition_by") or []
    part_clause = f"PARTITION BY {', '.join(quote_ident(p) for p in partition_by)}" if partition_by else ""
    mult = " * 100.0" if as_percent else ""
    expr = f"(CAST({val_col} AS DOUBLE) / NULLIF(SUM(CAST({val_col} AS DOUBLE)) OVER ({part_clause}), 0.0)){mult}"
    cols = [quote_ident(c.name) for c in ctx.input_schema.columns if c.name != share_col]
    cols.append(f"{expr} AS {quote_ident(share_col)}")
    sql = f"SELECT {', '.join(cols)} FROM {quote_ident(input_view)}"
    warnings = [
        {
            "code": "zero_universe_sum_guarded",
            "message": f"Share in '{share_col}' returns null if the total sum is zero.",
            "column": share_col,
        }
    ]
    return CompiledStep(
        sql=sql,
        params=[],
        output_schema=schema_share(step.params, ctx.input_schema),
        warnings=warnings,
    )


SHARE_OP = OpDefinition(
    opcode="share",
    implemented=True,
    validate_params=validate_share,
    output_schema=schema_share,
    compile=compile_share,
    description="Computes value / sum(value) share (fraction or percent) over universe or partition.",
)
