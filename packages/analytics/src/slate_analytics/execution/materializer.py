from __future__ import annotations

import math
from datetime import date, datetime
from decimal import Decimal
from typing import Any


def json_safe_value(val: Any) -> Any:
    """Convert DuckDB Python values into JSON-serializable representations."""
    if val is None:
        return None
    if isinstance(val, Decimal):
        return str(val)
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            return None
        return val
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    if isinstance(val, (int, bool, str)):
        return val
    if isinstance(val, bytes):
        return val.decode("utf-8", errors="replace")
    return str(val)


def rows_to_dicts(columns: list[str], rows: list[tuple[Any, ...]]) -> list[dict[str, Any]]:
    return [
        {col: json_safe_value(val) for col, val in zip(columns, row)}
        for row in rows
    ]
