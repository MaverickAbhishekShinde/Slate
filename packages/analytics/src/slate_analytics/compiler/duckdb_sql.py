from __future__ import annotations

from typing import Any


def quote_ident(name: str) -> str:
    """Safely double-quote a validated SQL identifier for DuckDB."""
    escaped = name.replace('"', '""')
    return f'"{escaped}"'


class ParameterBag:
    """Collects bound parameters for DuckDB positional `?` placeholders."""

    def __init__(self) -> None:
        self.values: list[Any] = []

    def add(self, value: Any) -> str:
        self.values.append(value)
        return "?"
