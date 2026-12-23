from __future__ import annotations

from slate_analytics.compiler.duckdb_sql import ParameterBag, quote_ident
from slate_analytics.models.config import DeterministicConfig
from slate_analytics.models.expr import (
    AndPredicate,
    BinaryExpr,
    CastExpr,
    CoalesceExpr,
    ColExpr,
    ComparisonPredicate,
    DatePartExpr,
    DateTruncExpr,
    Expr,
    IsNotNullPredicate,
    IsNullPredicate,
    LiteralExpr,
    NegExpr,
    NotPredicate,
    OrPredicate,
    Predicate,
)
from slate_analytics.models.types import duckdb_sql_type


def lower_expr(
    expr: Expr,
    bag: ParameterBag,
    config: DeterministicConfig | None = None,
) -> str:
    if isinstance(expr, ColExpr):
        return quote_ident(expr.name)

    if isinstance(expr, LiteralExpr):
        if expr.value is None:
            return "NULL"
        placeholder = bag.add(expr.value)
        if expr.value_type in ("date", "timestamp", "decimal"):
            sql_t = duckdb_sql_type(expr.value_type)
            return f"CAST({placeholder} AS {sql_t})"
        return placeholder

    if isinstance(expr, BinaryExpr):
        left = lower_expr(expr.left, bag, config)
        right = lower_expr(expr.right, bag, config)
        if expr.kind == "add":
            return f"({left} + {right})"
        if expr.kind == "sub":
            return f"({left} - {right})"
        if expr.kind == "mul":
            return f"({left} * {right})"
        if expr.kind == "div":
            # Divide-by-zero returns NULL safely (no crash)
            return f"(CAST({left} AS DOUBLE) / NULLIF(CAST({right} AS DOUBLE), 0.0))"
        raise ValueError(f"Unsupported binary op: {expr.kind}")

    if isinstance(expr, NegExpr):
        return f"(-({lower_expr(expr.expr, bag, config)}))"

    if isinstance(expr, CastExpr):
        inner = lower_expr(expr.expr, bag, config)
        sql_t = duckdb_sql_type(expr.to)
        return f"TRY_CAST({inner} AS {sql_t})"

    if isinstance(expr, CoalesceExpr):
        items = ", ".join(lower_expr(it, bag, config) for it in expr.items)
        return f"COALESCE({items})"

    if isinstance(expr, DateTruncExpr):
        inner = lower_expr(expr.expr, bag, config)
        grain_map = {
            "day": "day",
            "week": "week",
            "month": "month",
            "quarter": "quarter",
            "year": "year",
        }
        grain_sql = grain_map[expr.grain]
        return f"DATE_TRUNC('{grain_sql}', {inner})"

    if isinstance(expr, DatePartExpr):
        inner = lower_expr(expr.expr, bag, config)
        part_map = {
            "year": "year",
            "quarter": "quarter",
            "month": "month",
            "week": "week",
            "day": "day",
            "dow": "dow",
            "hour": "hour",
        }
        part_sql = part_map[expr.part]
        return f"CAST(DATE_PART('{part_sql}', {inner}) AS BIGINT)"

    raise ValueError(f"Unsupported expr node: {type(expr).__name__}")


def _lower_side(
    side: object,
    bag: ParameterBag,
    config: DeterministicConfig | None = None,
) -> str:
    if hasattr(side, "kind"):
        return lower_expr(side, bag, config)  # type: ignore[arg-type]
    if side is None:
        return "NULL"
    return bag.add(side)


def lower_predicate(
    pred: Predicate,
    bag: ParameterBag,
    config: DeterministicConfig | None = None,
) -> str:
    if isinstance(pred, AndPredicate):
        parts = [f"({lower_predicate(a, bag, config)})" for a in pred.args]
        return " AND ".join(parts)

    if isinstance(pred, OrPredicate):
        parts = [f"({lower_predicate(a, bag, config)})" for a in pred.args]
        return " OR ".join(parts)

    if isinstance(pred, NotPredicate):
        return f"NOT ({lower_predicate(pred.arg, bag, config)})"

    if isinstance(pred, IsNullPredicate):
        return f"{quote_ident(pred.column)} IS NULL"

    if isinstance(pred, IsNotNullPredicate):
        return f"{quote_ident(pred.column)} IS NOT NULL"

    if isinstance(pred, ComparisonPredicate):
        if isinstance(pred.left, str):
            left_sql = quote_ident(pred.left)
        else:
            left_sql = lower_expr(pred.left, bag, config)

        if pred.op == "contains":
            p = bag.add(f"%{pred.right}%")
            return f"({left_sql} ILIKE {p})"

        if pred.op == "in":
            assert isinstance(pred.right, list)
            placeholders = ", ".join(bag.add(v) for v in pred.right)
            return f"({left_sql} IN ({placeholders}))"

        if pred.op == "between":
            assert isinstance(pred.right, list) and len(pred.right) == 2
            lo = bag.add(pred.right[0])
            hi = bag.add(pred.right[1])
            return f"({left_sql} BETWEEN {lo} AND {hi})"

        right_sql = _lower_side(pred.right, bag, config)
        op_map = {
            "eq": "=",
            "neq": "!=",
            "lt": "<",
            "lte": "<=",
            "gt": ">",
            "gte": ">=",
        }
        return f"({left_sql} {op_map[pred.op]} {right_sql})"

    raise ValueError(f"Unsupported predicate node: {type(pred).__name__}")
