from __future__ import annotations

from typing import Any

from slate_analytics.compiler.duckdb_sql import quote_ident
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import RelationSchema, is_temporal
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition

ALLOWED_GRAINS = frozenset({"day", "week", "month", "quarter", "year"})


def validate_time_bucket(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    col = params.get("column")
    grain = params.get("grain")
    out_col = params.get("output_column")

    if not col or not schema.has_column(col):
        errors.append(
            ValidationError(
                code=ErrorCode.COLUMN_NOT_FOUND,
                message=f"time_bucket column '{col}' not found",
                user_message=f"Column '{col}' does not exist.",
                path=f"{path}.column",
                fix_hint=f"Available columns: {', '.join(schema.column_names())}",
            )
        )
    else:
        col_type = schema.get_type(col)
        if col_type is None or not is_temporal(col_type):
            errors.append(
                ValidationError(
                    code=ErrorCode.TYPE_MISMATCH,
                    message=f"time_bucket requires date or timestamp, got {col_type}",
                    user_message=f"Column '{col}' must be a date or timestamp to bucket by time.",
                    path=f"{path}.column",
                )
            )
    if grain not in ALLOWED_GRAINS:
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message=f"Invalid time_bucket grain '{grain}'",
                user_message=f"Time grain must be one of: {', '.join(sorted(ALLOWED_GRAINS))}.",
                path=f"{path}.grain",
            )
        )
    if not out_col or not isinstance(out_col, str):
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="time_bucket requires 'output_column'",
                user_message="Output column name is required for time bucketing.",
                path=f"{path}.output_column",
            )
        )
    return errors


def schema_time_bucket(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    out_col = params["output_column"]
    # Format buckets as ISO date/period string or date; use 'date' for day/week/month/quarter/year
    return schema.with_column(out_col, "date")


def compile_time_bucket(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    col = quote_ident(step.params["column"])
    grain = step.params["grain"]
    out_col = step.params["output_column"]
    parts = [quote_ident(c.name) for c in ctx.input_schema.columns if c.name != out_col]
    # DuckDB DATE_TRUNC returns TIMESTAMP; cast to DATE for clean ISO period keys
    if grain == "week" and ctx.deterministic_config.week_start == "sunday":
        bucket_expr = f"CAST(DATE_TRUNC('week', {col} + INTERVAL 1 DAY) - INTERVAL 1 DAY AS DATE)"
    else:
        bucket_expr = f"CAST(DATE_TRUNC('{grain}', {col}) AS DATE)"
    parts.append(f"{bucket_expr} AS {quote_ident(out_col)}")
    sql = f"SELECT {', '.join(parts)} FROM {quote_ident(input_view)}"
    return CompiledStep(sql=sql, params=[], output_schema=schema_time_bucket(step.params, ctx.input_schema))


TIME_BUCKET_OP = OpDefinition(
    opcode="time_bucket",
    implemented=True,
    validate_params=validate_time_bucket,
    output_schema=schema_time_bucket,
    compile=compile_time_bucket,
    description="Buckets a date/timestamp column into day, week, month, quarter, or year.",
)
