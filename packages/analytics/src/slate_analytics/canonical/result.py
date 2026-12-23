from __future__ import annotations

from typing import Any
from slate_analytics.canonical.hash import canonical_json, sha256_hex
from slate_analytics.models.types import ColumnSchema


def result_content_hash(
    schema: list[ColumnSchema],
    preview_rows: list[dict[str, Any]],
    row_count: int,
    status: str,
    warnings: list[dict[str, Any]],
    reliability: dict[str, Any],
) -> str:
    """Deterministic content hash ignoring wall-clock metadata."""
    payload = {
        "schema": [c.model_dump(mode="json") for c in schema],
        "preview_rows": preview_rows,
        "row_count": row_count,
        "status": status,
        "warnings": warnings,
        "reliability": reliability,
    }
    return sha256_hex(canonical_json(payload))
