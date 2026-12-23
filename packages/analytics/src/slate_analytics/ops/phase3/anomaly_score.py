from __future__ import annotations

from typing import Any

from slate_analytics.compiler.duckdb_sql import ParameterBag, quote_ident
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import RelationSchema, is_numeric
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition


def validate_anomaly_score(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    col = params.get("column")
    method = params.get("method", "both")
    if not col or not schema.has_column(col):
        errors.append(
            ValidationError(
                code=ErrorCode.COLUMN_NOT_FOUND,
                message=f"anomaly_score column '{col}' not found",
                user_message=f"Column '{col}' does not exist.",
                path=f"{path}.column",
            )
        )
    else:
        t = schema.get_type(col)
        if t is None or not is_numeric(t):
            errors.append(
                ValidationError(
                    code=ErrorCode.TYPE_MISMATCH,
                    message=f"anomaly_score requires numeric column, got {t}",
                    user_message=f"Column '{col}' must be numeric for anomaly scoring.",
                    path=f"{path}.column",
                )
            )
    if method not in ("zscore", "iqr", "both"):
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message=f"anomaly_score method must be 'zscore', 'iqr', or 'both', got '{method}'",
                user_message="Anomaly method must be zscore, iqr, or both.",
                path=f"{path}.method",
            )
        )
    for idx, p in enumerate(params.get("partition_by") or []):
        if not schema.has_column(p):
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"anomaly_score partition_by column '{p}' not found",
                    user_message=f"Column '{p}' does not exist.",
                    path=f"{path}.partition_by[{idx}]",
                )
            )
    return errors


def schema_anomaly_score(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    score_col = params.get("score_column", "anomaly_zscore")
    flag_col = params.get("flag_column", "is_anomaly")
    return schema.with_column(score_col, "float").with_column(flag_col, "boolean")


def compile_anomaly_score(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    bag = ParameterBag()
    col = quote_ident(step.params["column"])
    method = step.params.get("method", "both")
    z_thresh = float(step.params.get("z_threshold", 3.0))
    iqr_mult = float(step.params.get("iqr_multiplier", 1.5))
    score_col = step.params.get("score_column", "anomaly_zscore")
    flag_col = step.params.get("flag_column", "is_anomaly")
    partition_by = step.params.get("partition_by") or []
    part_clause = f"PARTITION BY {', '.join(quote_ident(p) for p in partition_by)}" if partition_by else ""

    base_cols = [quote_ident(c.name) for c in ctx.input_schema.columns if c.name not in (score_col, flag_col)]
    qv = quote_ident(input_view)

    z_expr = f"(CAST({col} AS DOUBLE) - AVG(CAST({col} AS DOUBLE)) OVER ({part_clause})) / NULLIF(STDDEV_SAMP(CAST({col} AS DOUBLE)) OVER ({part_clause}), 0.0)"
    q1_expr = f"QUANTILE_CONT(CAST({col} AS DOUBLE), 0.25) OVER ({part_clause})"
    q3_expr = f"QUANTILE_CONT(CAST({col} AS DOUBLE), 0.75) OVER ({part_clause})"

    if method == "zscore":
        z_ph = bag.add(z_thresh)
        flag_expr = f"COALESCE(ABS(__z) > {z_ph}, false)"
    elif method == "iqr":
        m_ph1 = bag.add(iqr_mult)
        m_ph2 = bag.add(iqr_mult)
        flag_expr = f"COALESCE(CAST({col} AS DOUBLE) < (__q1 - {m_ph1} * (__q3 - __q1)) OR CAST({col} AS DOUBLE) > (__q3 + {m_ph2} * (__q3 - __q1)), false)"
    else:
        z_ph = bag.add(z_thresh)
        m_ph1 = bag.add(iqr_mult)
        m_ph2 = bag.add(iqr_mult)
        flag_expr = f"COALESCE(ABS(__z) > {z_ph} OR CAST({col} AS DOUBLE) < (__q1 - {m_ph1} * (__q3 - __q1)) OR CAST({col} AS DOUBLE) > (__q3 + {m_ph2} * (__q3 - __q1)), false)"

    sql = f"""
    WITH scored AS (
        SELECT
            {', '.join(base_cols)},
            {z_expr} AS __z,
            {q1_expr} AS __q1,
            {q3_expr} AS __q3
        FROM {qv}
    )
    SELECT
        {', '.join(base_cols)},
        __z AS {quote_ident(score_col)},
        {flag_expr} AS {quote_ident(flag_col)}
    FROM scored
    """
    return CompiledStep(
        sql=sql,
        params=bag.values,
        output_schema=schema_anomaly_score(step.params, ctx.input_schema),
        stats_notes={
            "method": method,
            "z_threshold": z_thresh,
            "iqr_multiplier": iqr_mult,
            "non_gaussian_caution": True,
        },
    )


ANOMALY_SCORE_OP = OpDefinition(
    opcode="anomaly_score",
    implemented=True,
    validate_params=validate_anomaly_score,
    output_schema=schema_anomaly_score,
    compile=compile_anomaly_score,
    description="Flags unusual numeric observations using Z-score and/or IQR fences.",
)
