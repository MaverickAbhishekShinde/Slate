from __future__ import annotations

from typing import Any

from slate_analytics.compiler.duckdb_sql import ParameterBag, quote_ident
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import RelationSchema, is_numeric
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition


def validate_change(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    base = params.get("baseline_column")
    curr = params.get("current_column")
    mode = params.get("mode", "relative")
    out_col = params.get("output_column")

    for field_name, col in (("baseline_column", base), ("current_column", curr)):
        if not col or not schema.has_column(col):
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"change {field_name} '{col}' not found",
                    user_message=f"Column '{col}' does not exist.",
                    path=f"{path}.{field_name}",
                )
            )
        else:
            t = schema.get_type(col)
            if t is None or not is_numeric(t):
                errors.append(
                    ValidationError(
                        code=ErrorCode.TYPE_MISMATCH,
                        message=f"change {field_name} must be numeric, got {t}",
                        user_message=f"Column '{col}' must be numeric to compute change.",
                        path=f"{path}.{field_name}",
                    )
                )
    if mode not in ("absolute", "relative"):
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message=f"change mode must be 'absolute' or 'relative', got '{mode}'",
                user_message="Change mode must be 'absolute' or 'relative'.",
                path=f"{path}.mode",
            )
        )
    if not out_col or not isinstance(out_col, str):
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="change requires 'output_column'",
                user_message="Output column name is required for change calculation.",
                path=f"{path}.output_column",
            )
        )
    return errors


def schema_change(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    return schema.with_column(params["output_column"], "float")


def compile_change(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    bag = ParameterBag()
    base = quote_ident(step.params["baseline_column"])
    curr = quote_ident(step.params["current_column"])
    mode = step.params.get("mode", "relative")
    out_col = step.params["output_column"]
    eps = float(step.params.get("epsilon", 1e-12))

    if mode == "absolute":
        expr = f"(CAST({curr} AS DOUBLE) - CAST({base} AS DOUBLE))"
        warnings: list[dict[str, str | None]] = []
    else:
        eps_ph = bag.add(eps)
        expr = f"CASE WHEN ABS(CAST({base} AS DOUBLE)) <= {eps_ph} THEN NULL ELSE (CAST({curr} AS DOUBLE) - CAST({base} AS DOUBLE)) / ABS(CAST({base} AS DOUBLE)) END"
        warnings = [
            {
                "code": "zero_baseline_guarded",
                "message": f"Relative change in '{out_col}' returns null when baseline is zero.",
                "column": out_col,
            }
        ]

    cols = [quote_ident(c.name) for c in ctx.input_schema.columns if c.name != out_col]
    cols.append(f"{expr} AS {quote_ident(out_col)}")
    sql = f"SELECT {', '.join(cols)} FROM {quote_ident(input_view)}"
    return CompiledStep(
        sql=sql,
        params=bag.values,
        output_schema=schema_change(step.params, ctx.input_schema),
        warnings=warnings,
    )


CHANGE_OP = OpDefinition(
    opcode="change",
    implemented=True,
    validate_params=validate_change,
    output_schema=schema_change,
    compile=compile_change,
    description="Computes absolute or relative change between baseline and current numeric columns.",
)
