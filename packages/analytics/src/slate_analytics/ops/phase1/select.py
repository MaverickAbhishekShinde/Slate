from __future__ import annotations

from typing import Any

from slate_analytics.compiler.duckdb_sql import quote_ident
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import ColumnSchema, RelationSchema
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition


def validate_select(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    columns = params.get("columns")
    if not isinstance(columns, list) or len(columns) == 0:
        return [
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="select requires a non-empty 'columns' list",
                user_message="Please specify at least one column to select.",
                path=f"{path}.columns",
            )
        ]
    seen: set[str] = set()
    for idx, col in enumerate(columns):
        if not isinstance(col, dict) or not col.get("name"):
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message="Each select column entry must have a 'name'",
                    user_message="Invalid column selection entry.",
                    path=f"{path}.columns[{idx}]",
                )
            )
            continue
        name = col["name"]
        alias = col.get("alias") or name
        if not schema.has_column(name):
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"Column '{name}' not found in input schema",
                    user_message=f"Column '{name}' does not exist in this dataset.",
                    path=f"{path}.columns[{idx}].name",
                    fix_hint=f"Available columns: {', '.join(schema.column_names())}",
                )
            )
        if alias in seen:
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Duplicate output column alias '{alias}'",
                    user_message=f"Duplicate column name '{alias}' in selection.",
                    path=f"{path}.columns[{idx}].alias",
                )
            )
        seen.add(alias)
    return errors


def schema_select(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    out_cols: list[ColumnSchema] = []
    for col in params["columns"]:
        name = col["name"]
        alias = col.get("alias") or name
        col_type = schema.get_type(name) or "unknown"
        out_cols.append(ColumnSchema(name=alias, logical_type=col_type))
    return RelationSchema(columns=out_cols)


def compile_select(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    parts = []
    for col in step.params["columns"]:
        name = col["name"]
        alias = col.get("alias") or name
        if alias != name:
            parts.append(f"{quote_ident(name)} AS {quote_ident(alias)}")
        else:
            parts.append(quote_ident(name))
    sql = f"SELECT {', '.join(parts)} FROM {quote_ident(input_view)}"
    return CompiledStep(sql=sql, params=[], output_schema=schema_select(step.params, ctx.input_schema))


SELECT_OP = OpDefinition(
    opcode="select",
    implemented=True,
    validate_params=validate_select,
    output_schema=schema_select,
    compile=compile_select,
    description="Projects columns with optional rename/alias.",
)
