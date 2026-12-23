from __future__ import annotations

from typing import Any

from slate_analytics.compiler.duckdb_sql import quote_ident
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import ColumnSchema, RelationSchema, is_numeric, promote_agg_return
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition

ALLOWED_AGG_FNS = frozenset(
    {"count_rows", "count", "count_distinct", "sum", "mean", "median", "min", "max", "std", "var"}
)
NUMERIC_ONLY_FNS = frozenset({"sum", "mean", "median", "min", "max", "std", "var"})


def validate_aggregate(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    group_keys = params.get("group_keys") or []
    if not isinstance(group_keys, list):
        return [
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="group_keys must be a list of column names",
                user_message="Invalid grouping configuration.",
                path=f"{path}.group_keys",
            )
        ]
    seen_aliases: set[str] = set()
    for idx, key in enumerate(group_keys):
        if not isinstance(key, str) or not schema.has_column(key):
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"Group key column '{key}' not found in input schema",
                    user_message=f"Cannot group by '{key}' because it does not exist.",
                    path=f"{path}.group_keys[{idx}]",
                    fix_hint=f"Available columns: {', '.join(schema.column_names())}",
                )
            )
        seen_aliases.add(key)

    aggs = params.get("aggregations")
    if not isinstance(aggs, list) or len(aggs) == 0:
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="aggregate requires a non-empty 'aggregations' list",
                user_message="Aggregation step must specify at least one metric.",
                path=f"{path}.aggregations",
            )
        )
        return errors

    for idx, agg in enumerate(aggs):
        if not isinstance(agg, dict):
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message="Each aggregation must be an object",
                    user_message="Invalid aggregation entry.",
                    path=f"{path}.aggregations[{idx}]",
                )
            )
            continue
        fn = agg.get("fn")
        col = agg.get("column")
        alias = agg.get("alias")
        if fn not in ALLOWED_AGG_FNS:
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Unknown aggregate function '{fn}'",
                    user_message=f"Unsupported calculation function '{fn}'.",
                    path=f"{path}.aggregations[{idx}].fn",
                    fix_hint=f"Allowed functions: {', '.join(sorted(ALLOWED_AGG_FNS))}",
                )
            )
            continue
        if not alias or not isinstance(alias, str):
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message="Each aggregation requires a string 'alias'",
                    user_message="Aggregation output name is missing.",
                    path=f"{path}.aggregations[{idx}].alias",
                )
            )
            continue
        if alias in seen_aliases:
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Duplicate output column '{alias}'",
                    user_message=f"Duplicate column name '{alias}' in aggregation.",
                    path=f"{path}.aggregations[{idx}].alias",
                )
            )
        seen_aliases.add(alias)

        if fn == "count_rows":
            continue
        if not col or not isinstance(col, str):
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Aggregate '{fn}' requires a 'column'",
                    user_message=f"Function '{fn}' requires a column name.",
                    path=f"{path}.aggregations[{idx}].column",
                )
            )
            continue
        col_type = schema.get_type(col)
        if col_type is None:
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"Column '{col}' not found in input schema",
                    user_message=f"Column '{col}' does not exist in this dataset.",
                    path=f"{path}.aggregations[{idx}].column",
                    fix_hint=f"Available columns: {', '.join(schema.column_names())}",
                )
            )
            continue
        if fn in NUMERIC_ONLY_FNS and not is_numeric(col_type):
            errors.append(
                ValidationError(
                    code=ErrorCode.TYPE_MISMATCH,
                    message=f"Aggregate '{fn}' requires numeric column, got {col_type} for '{col}'",
                    user_message=f"Cannot compute '{fn}' on non-numeric column '{col}' ({col_type}).",
                    path=f"{path}.aggregations[{idx}].column",
                )
            )
    return errors


def schema_aggregate(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    cols: list[ColumnSchema] = []
    for key in params.get("group_keys") or []:
        cols.append(ColumnSchema(name=key, logical_type=schema.get_type(key) or "unknown"))
    for agg in params["aggregations"]:
        fn = agg["fn"]
        col = agg.get("column")
        col_type = schema.get_type(col) if col else None
        out_type = promote_agg_return(fn, col_type)
        cols.append(ColumnSchema(name=agg["alias"], logical_type=out_type))
    return RelationSchema(columns=cols)


def compile_aggregate(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    group_keys: list[str] = step.params.get("group_keys") or []
    select_parts: list[str] = [quote_ident(k) for k in group_keys]

    for agg in step.params["aggregations"]:
        fn = agg["fn"]
        col = agg.get("column")
        alias = quote_ident(agg["alias"])
        if fn == "count_rows":
            expr = "COUNT(*)"
        elif fn == "count":
            expr = f"COUNT({quote_ident(col)})"
        elif fn == "count_distinct":
            expr = f"COUNT(DISTINCT {quote_ident(col)})"
        elif fn == "sum":
            in_type = ctx.input_schema.get_type(col)
            if in_type == "integer":
                expr = f"CAST(SUM({quote_ident(col)}) AS BIGINT)"
            else:
                expr = f"SUM({quote_ident(col)})"
        elif fn == "mean":
            expr = f"AVG({quote_ident(col)})"
        elif fn == "median":
            expr = f"MEDIAN({quote_ident(col)})"
        elif fn == "min":
            expr = f"MIN({quote_ident(col)})"
        elif fn == "max":
            expr = f"MAX({quote_ident(col)})"
        elif fn == "std":
            expr = f"STDDEV_SAMP({quote_ident(col)})"
        elif fn == "var":
            expr = f"VAR_SAMP({quote_ident(col)})"
        else:
            raise ValueError(f"Unsupported aggregate fn: {fn}")
        select_parts.append(f"{expr} AS {alias}")

    sql = f"SELECT {', '.join(select_parts)} FROM {quote_ident(input_view)}"
    if group_keys:
        gb = ", ".join(quote_ident(k) for k in group_keys)
        sql += f" GROUP BY {gb}"
        # Deterministic ordering of groups
        sql += f" ORDER BY {gb}"
    return CompiledStep(sql=sql, params=[], output_schema=schema_aggregate(step.params, ctx.input_schema))


AGGREGATE_OP = OpDefinition(
    opcode="aggregate",
    implemented=True,
    validate_params=validate_aggregate,
    output_schema=schema_aggregate,
    compile=compile_aggregate,
    description="Groups rows and computes summary aggregations.",
)
