from __future__ import annotations

from typing import Annotated, Literal, Union
from pydantic import BaseModel, Field

from slate_analytics.models.types import LogicalType

TimeGrain = Literal["day", "week", "month", "quarter", "year"]
DatePart = Literal["year", "quarter", "month", "week", "day", "dow", "hour"]
ComparisonOp = Literal["eq", "neq", "lt", "lte", "gt", "gte", "in", "between", "contains"]


class ColExpr(BaseModel):
    kind: Literal["col"] = "col"
    name: str = Field(..., min_length=1)


class LiteralExpr(BaseModel):
    kind: Literal["literal"] = "literal"
    value: Union[None, bool, int, float, str] = None
    value_type: LogicalType


class BinaryExpr(BaseModel):
    kind: Literal["add", "sub", "mul", "div"]
    left: "Expr"
    right: "Expr"


class NegExpr(BaseModel):
    kind: Literal["neg"] = "neg"
    expr: "Expr"


class CastExpr(BaseModel):
    kind: Literal["cast"] = "cast"
    expr: "Expr"
    to: LogicalType


class CoalesceExpr(BaseModel):
    kind: Literal["coalesce"] = "coalesce"
    items: list["Expr"] = Field(..., min_length=2)


class DateTruncExpr(BaseModel):
    kind: Literal["date_trunc"] = "date_trunc"
    expr: "Expr"
    grain: TimeGrain


class DatePartExpr(BaseModel):
    kind: Literal["date_part"] = "date_part"
    expr: "Expr"
    part: DatePart


Expr = Annotated[
    Union[
        ColExpr,
        LiteralExpr,
        BinaryExpr,
        NegExpr,
        CastExpr,
        CoalesceExpr,
        DateTruncExpr,
        DatePartExpr,
    ],
    Field(discriminator="kind"),
]

BinaryExpr.model_rebuild()
NegExpr.model_rebuild()
CastExpr.model_rebuild()
CoalesceExpr.model_rebuild()
DateTruncExpr.model_rebuild()
DatePartExpr.model_rebuild()


class AndPredicate(BaseModel):
    op: Literal["and"] = "and"
    args: list["Predicate"] = Field(..., min_length=1)


class OrPredicate(BaseModel):
    op: Literal["or"] = "or"
    args: list["Predicate"] = Field(..., min_length=1)


class NotPredicate(BaseModel):
    op: Literal["not"] = "not"
    arg: "Predicate"


class IsNullPredicate(BaseModel):
    op: Literal["is_null"] = "is_null"
    column: str = Field(..., min_length=1)


class IsNotNullPredicate(BaseModel):
    op: Literal["is_not_null"] = "is_not_null"
    column: str = Field(..., min_length=1)


ScalarValue = Union[None, bool, int, float, str]


class ComparisonPredicate(BaseModel):
    op: ComparisonOp
    left: Union[str, Expr]
    right: Union[ScalarValue, list[ScalarValue], Expr]


Predicate = Annotated[
    Union[
        AndPredicate,
        OrPredicate,
        NotPredicate,
        IsNullPredicate,
        IsNotNullPredicate,
        ComparisonPredicate,
    ],
    Field(discriminator="op"),
]

AndPredicate.model_rebuild()
OrPredicate.model_rebuild()
NotPredicate.model_rebuild()
