from __future__ import annotations

import ast
from pathlib import Path

import pytest

from slate_analytics.expr.typecheck import infer_expr_type, validate_predicate
from slate_analytics.models.expr import (
    BinaryExpr,
    ColExpr,
    ComparisonPredicate,
    DatePartExpr,
    LiteralExpr,
)
from slate_analytics.models.types import (
    ColumnSchema,
    RelationSchema,
    promote_agg_return,
    promote_arithmetic,
)


def test_decimal_promotion_rules() -> None:
    # decimal stays decimal for sum/min/max and add/sub/mul with decimal or integer
    assert promote_arithmetic("decimal", "decimal", "add") == "decimal"
    assert promote_arithmetic("decimal", "integer", "sub") == "decimal"
    assert promote_arithmetic("integer", "decimal", "mul") == "decimal"
    # mixed with float -> float
    assert promote_arithmetic("decimal", "float", "add") == "float"
    assert promote_arithmetic("float", "decimal", "mul") == "float"
    # division -> float
    assert promote_arithmetic("decimal", "decimal", "div") == "float"
    assert promote_arithmetic("decimal", "integer", "div") == "float"
    assert promote_arithmetic("integer", "integer", "div") == "float"
    assert promote_arithmetic("integer", "integer", "add") == "integer"

    # aggregates
    assert promote_agg_return("sum", "decimal") == "decimal"
    assert promote_agg_return("min", "decimal") == "decimal"
    assert promote_agg_return("max", "decimal") == "decimal"
    assert promote_agg_return("mean", "decimal") == "float"
    assert promote_agg_return("sum", "integer") == "integer"
    assert promote_agg_return("count_rows", None) == "integer"


def test_expr_typecheck() -> None:
    schema = RelationSchema(
        columns=[
            ColumnSchema(name="price", logical_type="decimal"),
            ColumnSchema(name="qty", logical_type="integer"),
            ColumnSchema(name="name", logical_type="string"),
            ColumnSchema(name="ts", logical_type="date"),
        ]
    )
    t, errs = infer_expr_type(
        BinaryExpr(kind="mul", left=ColExpr(name="price"), right=ColExpr(name="qty")),
        schema,
    )
    assert not errs and t == "decimal"

    t_div, errs_div = infer_expr_type(
        BinaryExpr(kind="div", left=ColExpr(name="price"), right=ColExpr(name="qty")),
        schema,
    )
    assert not errs_div and t_div == "float"

    # Bad arithmetic with string
    t_bad, errs_bad = infer_expr_type(
        BinaryExpr(kind="add", left=ColExpr(name="price"), right=ColExpr(name="name")),
        schema,
    )
    assert t_bad is None and len(errs_bad) == 1

    # date_part hour rejected on date (requires timestamp)
    _, errs_hr = infer_expr_type(DatePartExpr(expr=ColExpr(name="ts"), part="hour"), schema)
    assert len(errs_hr) == 1

    # contains rejected on non-string
    pred_errs = validate_predicate(
        ComparisonPredicate(op="contains", left="qty", right="1"), schema
    )
    assert len(pred_errs) == 1


def test_no_polars_in_analytics_engine() -> None:
    src_root = Path(__file__).resolve().parents[1] / "src" / "slate_analytics"
    for py_file in src_root.rglob("*.py"):
        tree = ast.parse(py_file.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("polars"), f"Polars import in {py_file}"
            elif isinstance(node, ast.ImportFrom):
                if node.module and node.module.startswith("polars"):
                    pytest.fail(f"Polars import in {py_file}")
