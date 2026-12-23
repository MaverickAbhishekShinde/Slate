from __future__ import annotations

from typing import Any

from slate_analytics.compiler.duckdb_sql import ParameterBag, quote_ident
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import ColumnSchema, RelationSchema, is_numeric
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition


def validate_describe(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    cols = params.get("columns")
    if cols is not None:
        if not isinstance(cols, list) or len(cols) == 0:
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message="describe 'columns', when provided, must be a non-empty list",
                    user_message="Specify valid columns to describe.",
                    path=f"{path}.columns",
                )
            )
            return errors
        for idx, c in enumerate(cols):
            if not schema.has_column(c):
                errors.append(
                    ValidationError(
                        code=ErrorCode.COLUMN_NOT_FOUND,
                        message=f"describe column '{c}' not found",
                        user_message=f"Column '{c}' does not exist.",
                        path=f"{path}.columns[{idx}]",
                    )
                )
    return errors


def schema_describe(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    return RelationSchema(
        columns=[
            ColumnSchema(name="column", logical_type="string"),
            ColumnSchema(name="logical_type", logical_type="string"),
            ColumnSchema(name="n", logical_type="integer"),
            ColumnSchema(name="null_rate", logical_type="float"),
            ColumnSchema(name="distinct_count", logical_type="integer"),
            ColumnSchema(name="mean", logical_type="float"),
            ColumnSchema(name="median", logical_type="float"),
            ColumnSchema(name="min", logical_type="string"),
            ColumnSchema(name="max", logical_type="string"),
        ]
    )


def compile_describe(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    bag = ParameterBag()
    req_cols = step.params.get("columns")
    target_cols = [c for c in ctx.input_schema.columns if (req_cols is None or c.name in req_cols)]
    qv = quote_ident(input_view)
    unions: list[str] = []
    for c in target_cols:
        qc = quote_ident(c.name)
        name_ph = bag.add(c.name)
        type_ph = bag.add(c.logical_type)
        if is_numeric(c.logical_type):
            mean_sql = f"CAST(AVG(CAST({qc} AS DOUBLE)) AS DOUBLE)"
            med_sql = f"CAST(MEDIAN(CAST({qc} AS DOUBLE)) AS DOUBLE)"
        else:
            mean_sql = "CAST(NULL AS DOUBLE)"
            med_sql = "CAST(NULL AS DOUBLE)"
        unions.append(
            f"""
            SELECT
                {name_ph} AS "column",
                {type_ph} AS "logical_type",
                CAST(COUNT({qc}) AS BIGINT) AS "n",
                CASE WHEN COUNT(*) = 0 THEN 0.0 ELSE CAST(COUNT(*) - COUNT({qc}) AS DOUBLE) / CAST(COUNT(*) AS DOUBLE) END AS "null_rate",
                CAST(COUNT(DISTINCT {qc}) AS BIGINT) AS "distinct_count",
                {mean_sql} AS "mean",
                {med_sql} AS "median",
                CAST(MIN({qc}) AS VARCHAR) AS "min",
                CAST(MAX({qc}) AS VARCHAR) AS "max"
            FROM {qv}
            """
        )
    sql = " UNION ALL ".join(unions)
    return CompiledStep(sql=sql, params=bag.values, output_schema=schema_describe(step.params, ctx.input_schema))


DESCRIBE_OP = OpDefinition(
    opcode="describe",
    implemented=True,
    validate_params=validate_describe,
    output_schema=schema_describe,
    compile=compile_describe,
    description="Compact scoped summary statistics for selected or all columns.",
)
