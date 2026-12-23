from __future__ import annotations

from typing import Any
from pydantic import TypeAdapter, ValidationError as PydanticValidationError

from slate_analytics.compiler.duckdb_sql import ParameterBag, quote_ident
from slate_analytics.compiler.expr_lower import lower_expr
from slate_analytics.expr.typecheck import infer_expr_type
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.expr import BinaryExpr, Expr
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import ColumnSchema, RelationSchema
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition

_EXPR_ADAPTER: TypeAdapter[Expr] = TypeAdapter(Expr)


def _contains_div(expr: Expr) -> bool:
    if isinstance(expr, BinaryExpr):
        if expr.kind == "div":
            return True
        return _contains_div(expr.left) or _contains_div(expr.right)
    if hasattr(expr, "expr"):
        return _contains_div(getattr(expr, "expr"))
    if hasattr(expr, "items"):
        return any(_contains_div(it) for it in getattr(expr, "items"))
    return False


def validate_derive(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    columns = params.get("columns")
    if not isinstance(columns, list) or len(columns) == 0:
        return [
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="derive requires a non-empty 'columns' list",
                user_message="Derived calculation step must define at least one column.",
                path=f"{path}.columns",
            )
        ]
    cur_schema = schema.model_copy(deep=True)
    for idx, col in enumerate(columns):
        if not isinstance(col, dict) or not col.get("name") or "expr" not in col:
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message="Each derive column requires 'name' and 'expr'",
                    user_message="Invalid derived column definition.",
                    path=f"{path}.columns[{idx}]",
                )
            )
            continue
        try:
            expr = _EXPR_ADAPTER.validate_python(col["expr"])
        except PydanticValidationError as exc:
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Invalid expr AST: {exc}",
                    user_message="Derived calculation expression is invalid.",
                    path=f"{path}.columns[{idx}].expr",
                )
            )
            continue
        inferred, e = infer_expr_type(expr, cur_schema, f"{path}.columns[{idx}].expr")
        errors.extend(e)
        if inferred is not None:
            cur_schema = cur_schema.with_column(col["name"], inferred)
    return errors


def schema_derive(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    cur_schema = schema.model_copy(deep=True)
    for col in params["columns"]:
        expr = _EXPR_ADAPTER.validate_python(col["expr"])
        inferred, _ = infer_expr_type(expr, cur_schema)
        if inferred is not None:
            cur_schema = cur_schema.with_column(col["name"], inferred)
        else:
            cur_schema = cur_schema.with_column(col["name"], "unknown")
    return cur_schema


def compile_derive(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    bag = ParameterBag()
    select_parts: list[str] = []
    derived_names: set[str] = {c["name"] for c in step.params["columns"]}
    # Keep existing non-overwritten columns first
    for c in ctx.input_schema.columns:
        if c.name not in derived_names:
            select_parts.append(quote_ident(c.name))

    warnings: list[dict[str, str | None]] = []
    for col in step.params["columns"]:
        name = col["name"]
        expr = _EXPR_ADAPTER.validate_python(col["expr"])
        expr_sql = lower_expr(expr, bag, ctx.deterministic_config)
        select_parts.append(f"{expr_sql} AS {quote_ident(name)}")
        if _contains_div(expr):
            warnings.append(
                {
                    "code": "division_null_safe",
                    "message": f"Division in '{name}' maps divide-by-zero to null.",
                    "column": name,
                }
            )
    sql = f"SELECT {', '.join(select_parts)} FROM {quote_ident(input_view)}"
    return CompiledStep(
        sql=sql,
        params=bag.values,
        output_schema=schema_derive(step.params, ctx.input_schema),
        warnings=warnings,
    )


DERIVE_OP = OpDefinition(
    opcode="derive",
    implemented=True,
    validate_params=validate_derive,
    output_schema=schema_derive,
    compile=compile_derive,
    description="Adds calculated columns using the allowlisted Expr AST.",
)
