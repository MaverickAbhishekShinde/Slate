from __future__ import annotations

from typing import Any
from slate_analytics.models.expr import Expr, Predicate


def canonicalize_expr(expr: Expr) -> dict[str, Any]:
    return expr.model_dump(mode="json")


def canonicalize_predicate(pred: Predicate) -> dict[str, Any]:
    return pred.model_dump(mode="json")
