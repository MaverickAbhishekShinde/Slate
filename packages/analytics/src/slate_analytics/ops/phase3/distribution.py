from __future__ import annotations

from typing import Any

from slate_analytics.compiler.duckdb_sql import ParameterBag, quote_ident
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import ColumnSchema, RelationSchema, is_numeric
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition


def validate_distribution(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    col = params.get("column")
    if not col or not schema.has_column(col):
        return [
            ValidationError(
                code=ErrorCode.COLUMN_NOT_FOUND,
                message=f"distribution column '{col}' not found",
                user_message=f"Column '{col}' does not exist.",
                path=f"{path}.column",
            )
        ]
    kind = params.get("kind", "auto")
    if kind not in ("auto", "histogram", "value_counts"):
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message=f"Invalid distribution kind '{kind}'",
                user_message="Distribution kind must be auto, histogram, or value_counts.",
                path=f"{path}.kind",
            )
        )
    col_type = schema.get_type(col)
    if kind == "histogram" and (col_type is None or not is_numeric(col_type)):
        errors.append(
            ValidationError(
                code=ErrorCode.TYPE_MISMATCH,
                message=f"histogram requires numeric column, got {col_type}",
                user_message=f"Cannot build a histogram for non-numeric column '{col}'.",
                path=f"{path}.kind",
            )
        )
    return errors


def _effective_kind(params: dict[str, Any], schema: RelationSchema) -> str:
    kind = params.get("kind", "auto")
    if kind != "auto":
        return kind
    col_type = schema.get_type(params["column"])
    return "histogram" if (col_type is not None and is_numeric(col_type)) else "value_counts"


def schema_distribution(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    eff = _effective_kind(params, schema)
    if eff == "histogram":
        return RelationSchema(
            columns=[
                ColumnSchema(name="bin", logical_type="integer"),
                ColumnSchema(name="bin_start", logical_type="float"),
                ColumnSchema(name="bin_end", logical_type="float"),
                ColumnSchema(name="count", logical_type="integer"),
                ColumnSchema(name="density", logical_type="float"),
            ]
        )
    return RelationSchema(
        columns=[
            ColumnSchema(name="value", logical_type="string"),
            ColumnSchema(name="count", logical_type="integer"),
            ColumnSchema(name="share", logical_type="float"),
        ]
    )


def compile_distribution(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    col = step.params["column"]
    qc = quote_ident(col)
    qv = quote_ident(input_view)
    eff = _effective_kind(step.params, ctx.input_schema)
    bag = ParameterBag()

    if eff == "histogram":
        max_bins = min(int(step.params.get("max_bins", 10)), ctx.resource_limits.max_bins)
        bins_ph = bag.add(max_bins)
        bins_ph2 = bag.add(max_bins)
        bins_ph3 = bag.add(max_bins)
        sql = f"""
        WITH stats AS (
            SELECT
                MIN(CAST({qc} AS DOUBLE)) AS mn,
                MAX(CAST({qc} AS DOUBLE)) AS mx,
                COUNT({qc}) AS total_n
            FROM {qv}
            WHERE {qc} IS NOT NULL
        ),
        binned AS (
            SELECT
                CASE
                    WHEN stats.mx = stats.mn THEN 1
                    ELSE LEAST({bins_ph}, GREATEST(1, CAST(FLOOR((CAST({qc} AS DOUBLE) - stats.mn) / ((stats.mx - stats.mn) / {bins_ph2})) AS BIGINT) + 1))
                END AS bin
            FROM {qv}, stats
            WHERE {qc} IS NOT NULL
        )
        SELECT
            CAST(b.bin AS BIGINT) AS "bin",
            stats.mn + (b.bin - 1) * (CASE WHEN stats.mx = stats.mn THEN 0.0 ELSE (stats.mx - stats.mn) / {bins_ph3} END) AS "bin_start",
            stats.mn + b.bin * (CASE WHEN stats.mx = stats.mn THEN 0.0 ELSE (stats.mx - stats.mn) / {bins_ph3} END) AS "bin_end",
            CAST(COUNT(*) AS BIGINT) AS "count",
            CAST(COUNT(*) AS DOUBLE) / NULLIF(CAST(stats.total_n AS DOUBLE), 0.0) AS "density"
        FROM binned b, stats
        GROUP BY b.bin, stats.mn, stats.mx, stats.total_n
        ORDER BY b.bin ASC
        """
        # Add the 4th placeholder param matching bins_ph3 twice above
        bag.values.append(max_bins)
        return CompiledStep(sql=sql, params=bag.values, output_schema=schema_distribution(step.params, ctx.input_schema))

    # value_counts with top-K + __other__
    max_cats = min(int(step.params.get("max_category_values", 20)), ctx.resource_limits.max_category_values)
    k_ph = bag.add(max_cats)
    sql = f"""
    WITH counts AS (
        SELECT COALESCE(CAST({qc} AS VARCHAR), '(null)') AS "value", COUNT(*) AS "cnt"
        FROM {qv}
        GROUP BY 1
    ),
    ranked AS (
        SELECT "value", "cnt",
               ROW_NUMBER() OVER (ORDER BY "cnt" DESC, "value" ASC) AS rn,
               SUM("cnt") OVER () AS total_n
        FROM counts
    ),
    grouped AS (
        SELECT
            CASE WHEN rn <= {k_ph} THEN "value" ELSE '__other__' END AS "value",
            SUM("cnt") AS "count",
            MAX(total_n) AS total_n
        FROM ranked
        GROUP BY 1
    )
    SELECT
        "value",
        CAST("count" AS BIGINT) AS "count",
        CAST("count" AS DOUBLE) / NULLIF(CAST(total_n AS DOUBLE), 0.0) AS "share"
    FROM grouped
    ORDER BY "count" DESC, "value" ASC
    """
    return CompiledStep(sql=sql, params=bag.values, output_schema=schema_distribution(step.params, ctx.input_schema))


DISTRIBUTION_OP = OpDefinition(
    opcode="distribution",
    implemented=True,
    validate_params=validate_distribution,
    output_schema=schema_distribution,
    compile=compile_distribution,
    description="Computes histogram (numeric) or capped value counts (categorical).",
)
