from __future__ import annotations

from typing import Any

from slate_analytics.compiler.duckdb_sql import ParameterBag, quote_ident
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import ColumnSchema, RelationSchema, is_numeric
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition


def validate_percentile(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    col = params.get("column")
    probs = params.get("probs")
    if not col or not schema.has_column(col):
        errors.append(
            ValidationError(
                code=ErrorCode.COLUMN_NOT_FOUND,
                message=f"percentile column '{col}' not found",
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
                    message=f"percentile requires numeric column, got {t}",
                    user_message=f"Column '{col}' must be numeric to calculate percentiles.",
                    path=f"{path}.column",
                )
            )
    if not isinstance(probs, list) or len(probs) == 0:
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="percentile requires non-empty 'probs' list in (0, 1)",
                user_message="Specify at least one percentile between 0 and 1 (e.g., 0.5, 0.95).",
                path=f"{path}.probs",
            )
        )
    else:
        for idx, p in enumerate(probs):
            if not isinstance(p, (int, float)) or isinstance(p, bool) or not (0.0 < float(p) < 1.0):
                errors.append(
                    ValidationError(
                        code=ErrorCode.PLAN_INVALID,
                        message=f"percentile prob must be strictly in (0, 1), got {p}",
                        user_message="Percentiles must be strictly between 0 and 1.",
                        path=f"{path}.probs[{idx}]",
                    )
                )
    for idx, k in enumerate(params.get("group_keys") or []):
        if not schema.has_column(k):
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"percentile group_key '{k}' not found",
                    user_message=f"Column '{k}' does not exist.",
                    path=f"{path}.group_keys[{idx}]",
                )
            )
    return errors


def _prob_col_name(p: float) -> str:
    pct = p * 100.0
    if pct.is_integer():
        return f"p{int(pct)}"
    return f"p{str(pct).replace('.', '_')}"


def schema_percentile(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    cols: list[ColumnSchema] = []
    for k in params.get("group_keys") or []:
        cols.append(ColumnSchema(name=k, logical_type=schema.get_type(k) or "unknown"))
    cols.append(ColumnSchema(name="n", logical_type="integer"))
    for p in params["probs"]:
        cols.append(ColumnSchema(name=_prob_col_name(float(p)), logical_type="float"))
    return RelationSchema(columns=cols)


def compile_percentile(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    bag = ParameterBag()
    qc = quote_ident(step.params["column"])
    group_keys: list[str] = step.params.get("group_keys") or []
    select_parts: list[str] = [quote_ident(k) for k in group_keys]
    select_parts.append(f"CAST(COUNT({qc}) AS BIGINT) AS \"n\"")
    for p in step.params["probs"]:
        pf = float(p)
        ph = bag.add(pf)
        alias = quote_ident(_prob_col_name(pf))
        select_parts.append(f"CAST(QUANTILE_CONT(CAST({qc} AS DOUBLE), {ph}) AS DOUBLE) AS {alias}")
    sql = f"SELECT {', '.join(select_parts)} FROM {quote_ident(input_view)}"
    if group_keys:
        gb = ", ".join(quote_ident(k) for k in group_keys)
        sql += f" GROUP BY {gb} ORDER BY {gb}"
    return CompiledStep(sql=sql, params=bag.values, output_schema=schema_percentile(step.params, ctx.input_schema))


PERCENTILE_OP = OpDefinition(
    opcode="percentile",
    implemented=True,
    validate_params=validate_percentile,
    output_schema=schema_percentile,
    compile=compile_percentile,
    description="Computes empirical continuous quantiles (percentiles) for a numeric column.",
)
