from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

LogicalType = Literal[
    "integer",
    "float",
    "decimal",
    "boolean",
    "string",
    "date",
    "timestamp",
    "unknown",
]

NUMERIC_TYPES: frozenset[LogicalType] = frozenset({"integer", "float", "decimal"})
TEMPORAL_TYPES: frozenset[LogicalType] = frozenset({"date", "timestamp"})
INTEGER_TYPES: frozenset[LogicalType] = frozenset({"integer"})


def is_numeric(t: LogicalType) -> bool:
    return t in NUMERIC_TYPES


def is_temporal(t: LogicalType) -> bool:
    return t in TEMPORAL_TYPES


def promote_arithmetic(left: LogicalType, right: LogicalType, op: str) -> LogicalType:
    """Promote logical types for binary arithmetic per spec §9.2 + D1 (decimal rules).

    - div always returns float for numeric operands
    - decimal stays decimal for add/sub/mul with decimal or integer
    - decimal mixed with float becomes float
    - integer with integer stays integer for add/sub/mul
    - integer with float becomes float
    """
    if not (is_numeric(left) and is_numeric(right)):
        raise TypeError(f"Arithmetic op '{op}' requires numeric types, got {left} and {right}")
    if op == "div":
        return "float"
    if left == "float" or right == "float":
        return "float"
    if left == "decimal" or right == "decimal":
        return "decimal"
    return "integer"


def promote_agg_return(fn: str, input_type: LogicalType | None) -> LogicalType:
    """Return logical type for an aggregate function per spec §9.2 + D1."""
    if fn in ("count_rows", "count", "count_distinct"):
        return "integer"
    if input_type is None or not is_numeric(input_type):
        raise TypeError(f"Aggregate '{fn}' requires a numeric column, got {input_type}")
    if fn in ("sum", "min", "max"):
        if input_type == "decimal":
            return "decimal"
        if input_type == "integer":
            return "integer"
        return "float"
    # mean, median, std, var always return float
    return "float"


def types_comparable(left: LogicalType, right: LogicalType) -> bool:
    if left == "unknown" or right == "unknown":
        return False
    if left == right:
        return True
    if is_numeric(left) and is_numeric(right):
        return True
    if is_temporal(left) and is_temporal(right):
        return True
    return False


def map_duckdb_type(duckdb_type: str) -> LogicalType:
    """Map a DuckDB physical type string into a SLATE LogicalType."""
    t = duckdb_type.upper().strip()
    if any(k in t for k in ("DECIMAL", "NUMERIC")):
        return "decimal"
    if any(k in t for k in ("TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT", "INT", "UTINYINT", "USMALLINT", "UINTEGER", "UBIGINT")):
        return "integer"
    if any(k in t for k in ("FLOAT", "DOUBLE", "REAL")):
        return "float"
    if "BOOL" in t:
        return "boolean"
    if "TIMESTAMP" in t or "DATETIME" in t:
        return "timestamp"
    if t == "DATE":
        return "date"
    if any(k in t for k in ("VARCHAR", "CHAR", "TEXT", "STRING", "UUID")):
        return "string"
    return "unknown"


def duckdb_sql_type(logical_type: LogicalType) -> str:
    mapping: dict[LogicalType, str] = {
        "integer": "BIGINT",
        "float": "DOUBLE",
        "decimal": "DECIMAL(18, 4)",
        "boolean": "BOOLEAN",
        "string": "VARCHAR",
        "date": "DATE",
        "timestamp": "TIMESTAMP",
    }
    if logical_type not in mapping:
        raise ValueError(f"Cannot cast to logical type '{logical_type}'")
    return mapping[logical_type]


class ColumnSchema(BaseModel):
    name: str = Field(..., min_length=1)
    logical_type: LogicalType


class RelationSchema(BaseModel):
    columns: list[ColumnSchema] = Field(default_factory=list)

    def has_column(self, name: str) -> bool:
        return any(c.name == name for c in self.columns)

    def get_column(self, name: str) -> ColumnSchema | None:
        for c in self.columns:
            if c.name == name:
                return c
        return None

    def get_type(self, name: str) -> LogicalType | None:
        col = self.get_column(name)
        return col.logical_type if col else None

    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]

    def with_column(self, name: str, logical_type: LogicalType) -> "RelationSchema":
        cols = [c for c in self.columns if c.name != name]
        cols.append(ColumnSchema(name=name, logical_type=logical_type))
        return RelationSchema(columns=cols)
