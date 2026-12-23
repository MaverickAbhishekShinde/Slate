from __future__ import annotations

from typing import Any
from pydantic import TypeAdapter, ValidationError as PydanticValidationError

from slate_analytics.compiler.duckdb_sql import ParameterBag, quote_ident
from slate_analytics.compiler.expr_lower import lower_predicate
from slate_analytics.expr.typecheck import validate_predicate
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.expr import Predicate
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import ColumnSchema, RelationSchema, is_numeric
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition

_PRED_ADAPTER: TypeAdapter[Predicate] = TypeAdapter(Predicate)


def _slice_predicate(slice_def: Any, schema: RelationSchema, path: str) -> tuple[Predicate | None, list[ValidationError]]:
    if not isinstance(slice_def, dict):
        return None, [
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="compare slice must be an object with 'filter' or ('column' and 'equals')",
                user_message="Invalid comparison slice definition.",
                path=path,
            )
        ]
    if "filter" in slice_def:
        try:
            pred = _PRED_ADAPTER.validate_python(slice_def["filter"])
        except PydanticValidationError as exc:
            return None, [
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Invalid slice predicate: {exc}",
                    user_message="Comparison filter condition is invalid.",
                    path=f"{path}.filter",
                )
            ]
        return pred, validate_predicate(pred, schema, f"{path}.filter")
    if "column" in slice_def and "equals" in slice_def:
        raw = {"op": "eq", "left": slice_def["column"], "right": slice_def["equals"]}
        pred = _PRED_ADAPTER.validate_python(raw)
        return pred, validate_predicate(pred, schema, path)
    return None, [
        ValidationError(
            code=ErrorCode.PLAN_INVALID,
            message="compare slice requires 'filter' or both 'column' and 'equals'",
            user_message="Comparison slice is incomplete.",
            path=path,
        )
    ]


def validate_compare(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    for side in ("left", "right"):
        if side not in params:
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"compare requires '{side}' slice",
                    user_message=f"Comparison is missing the {side} group.",
                    path=f"{path}.{side}",
                )
            )
        else:
            _, se = _slice_predicate(params[side], schema, f"{path}.{side}")
            errors.extend(se)

    align_keys = params.get("align_keys") or []
    for idx, k in enumerate(align_keys):
        if not schema.has_column(k):
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"compare align_key '{k}' not found",
                    user_message=f"Column '{k}' does not exist.",
                    path=f"{path}.align_keys[{idx}]",
                )
            )

    metrics = params.get("metrics")
    if not isinstance(metrics, list) or len(metrics) == 0:
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="compare requires non-empty 'metrics' list",
                user_message="Comparison must specify at least one metric.",
                path=f"{path}.metrics",
            )
        )
    else:
        for idx, m in enumerate(metrics):
            if isinstance(m, str):
                col = m
            elif isinstance(m, dict):
                col = m.get("column")
            else:
                col = None
            if not col or not schema.has_column(col):
                errors.append(
                    ValidationError(
                        code=ErrorCode.COLUMN_NOT_FOUND,
                        message=f"compare metric column '{col}' not found",
                        user_message=f"Metric column '{col}' does not exist.",
                        path=f"{path}.metrics[{idx}]",
                    )
                )
            else:
                t = schema.get_type(col)
                if t is None or not is_numeric(t):
                    errors.append(
                        ValidationError(
                            code=ErrorCode.TYPE_MISMATCH,
                            message=f"compare metric '{col}' must be numeric, got {t}",
                            user_message=f"Metric '{col}' must be numeric for comparison.",
                            path=f"{path}.metrics[{idx}]",
                        )
                    )
    change_mode = params.get("change_mode", "absolute")
    if change_mode not in ("absolute", "relative"):
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message=f"compare change_mode must be 'absolute' or 'relative', got '{change_mode}'",
                user_message="Change mode must be 'absolute' or 'relative'.",
                path=f"{path}.change_mode",
            )
        )
    return errors


def _normalize_metrics(metrics: list[Any]) -> list[tuple[str, str, str]]:
    """Return list of (col, agg_fn, alias_base)."""
    out: list[tuple[str, str, str]] = []
    for m in metrics:
        if isinstance(m, str):
            out.append((m, "sum", m))
        else:
            col = m["column"]
            fn = m.get("fn", "sum")
            alias = m.get("alias") or col
            out.append((col, fn, alias))
    return out


def schema_compare(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    cols: list[ColumnSchema] = []
    for k in params.get("align_keys") or []:
        cols.append(ColumnSchema(name=k, logical_type=schema.get_type(k) or "unknown"))
    change_mode = params.get("change_mode", "absolute")
    for _, _, base in _normalize_metrics(params["metrics"]):
        cols.append(ColumnSchema(name=f"{base}_left", logical_type="float"))
        cols.append(ColumnSchema(name=f"{base}_right", logical_type="float"))
        cols.append(ColumnSchema(name=f"{base}_delta", logical_type="float"))
        if change_mode == "relative":
            cols.append(ColumnSchema(name=f"{base}_rel_change", logical_type="float"))
    return RelationSchema(columns=cols)


def compile_compare(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    bag = ParameterBag()
    left_pred, _ = _slice_predicate(step.params["left"], ctx.input_schema, "left")
    right_pred, _ = _slice_predicate(step.params["right"], ctx.input_schema, "right")
    assert left_pred is not None and right_pred is not None

    align_keys: list[str] = step.params.get("align_keys") or []
    change_mode = step.params.get("change_mode", "absolute")
    metrics = _normalize_metrics(step.params["metrics"])

    fn_map = {"sum": "SUM", "mean": "AVG", "avg": "AVG", "min": "MIN", "max": "MAX", "count": "COUNT", "median": "MEDIAN"}

    cte_parts: list[str] = [quote_ident(k) for k in align_keys]
    outer_parts: list[str] = [quote_ident(k) for k in align_keys]
    for col, fn, base in metrics:
        sql_fn = fn_map.get(fn, "SUM")
        qc = quote_ident(col)
        lw = lower_predicate(left_pred, bag, ctx.deterministic_config)
        rw = lower_predicate(right_pred, bag, ctx.deterministic_config)
        l_alias = quote_ident(f"{base}_left")
        r_alias = quote_ident(f"{base}_right")
        cte_parts.append(f"CAST({sql_fn}({qc}) FILTER (WHERE {lw}) AS DOUBLE) AS {l_alias}")
        cte_parts.append(f"CAST({sql_fn}({qc}) FILTER (WHERE {rw}) AS DOUBLE) AS {r_alias}")
        outer_parts.append(l_alias)
        outer_parts.append(r_alias)
        outer_parts.append(f"({r_alias} - {l_alias}) AS {quote_ident(f'{base}_delta')}")
        if change_mode == "relative":
            outer_parts.append(
                f"CASE WHEN ABS({l_alias}) <= 1e-12 OR {l_alias} IS NULL THEN NULL ELSE ({r_alias} - {l_alias}) / ABS({l_alias}) END AS {quote_ident(f'{base}_rel_change')}"
            )

    cte_sql = f"SELECT {', '.join(cte_parts)} FROM {quote_ident(input_view)}"
    if align_keys:
        gb = ", ".join(quote_ident(k) for k in align_keys)
        cte_sql += f" GROUP BY {gb}"
    sql = f"WITH __cmp AS ({cte_sql}) SELECT {', '.join(outer_parts)} FROM __cmp"
    if align_keys:
        gb = ", ".join(quote_ident(k) for k in align_keys)
        sql += f" ORDER BY {gb}"

    return CompiledStep(
        sql=sql,
        params=bag.values,
        output_schema=schema_compare(step.params, ctx.input_schema),
    )


COMPARE_OP = OpDefinition(
    opcode="compare",
    implemented=True,
    validate_params=validate_compare,
    output_schema=schema_compare,
    compile=compile_compare,
    description="Aligns two filtered slices and computes side-by-side metrics and deltas.",
)
