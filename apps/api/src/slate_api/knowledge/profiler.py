from __future__ import annotations

from typing import Any

import polars as pl

from slate_api.knowledge.pii import detect_pii_columns, mask_samples_for_ai


def profile_parquet_with_polars(
    parquet_path: str,
    columns_meta: list[dict[str, str]],
) -> dict[str, Any]:
    """Profile a versioned Parquet file using Polars (outside DuckDB plan execution)."""
    df = pl.read_parquet(parquet_path)
    row_count = df.height
    dup_count = int(row_count - df.n_unique()) if row_count > 0 else 0

    col_type_map = {c["name"]: c["logical_type"] for c in columns_meta}
    profiles: list[dict[str, Any]] = []
    samples_by_col: dict[str, list[Any]] = {}
    date_coverage: dict[str, dict[str, str | None]] = {}
    quality_issues: list[str] = []

    if dup_count > 0:
        quality_issues.append(f"{dup_count} duplicate row(s) detected ({dup_count / max(row_count, 1) * 100:.1f}%).")

    for cname in df.columns:
        s = df[cname]
        ltype = col_type_map.get(cname, "string")
        null_count = int(s.null_count())
        null_rate = round(null_count / row_count, 4) if row_count > 0 else 0.0
        n_unique = int(s.n_unique())
        non_null_vals = s.drop_nulls().head(5).to_list()
        samples_by_col[cname] = [str(v) if not isinstance(v, (int, float, bool)) else v for v in non_null_vals]

        entry: dict[str, Any] = {
            "name": cname,
            "logical_type": ltype,
            "null_count": null_count,
            "null_rate": null_rate,
            "distinct_count": n_unique,
            "cardinality_ratio": round(n_unique / row_count, 4) if row_count > 0 else 0.0,
            "min": None,
            "max": None,
            "mean": None,
            "sample_values": samples_by_col[cname],
            "top_values": [],
        }

        if null_rate > 0.2:
            quality_issues.append(f"Column '{cname}' has {null_rate * 100:.1f}% missing values.")

        if row_count > 0 and null_count < row_count:
            if ltype in ("integer", "float", "decimal"):
                entry["min"] = float(s.min()) if s.min() is not None else None  # type: ignore[arg-type]
                entry["max"] = float(s.max()) if s.max() is not None else None  # type: ignore[arg-type]
                entry["mean"] = round(float(s.mean()), 4) if s.mean() is not None else None  # type: ignore[arg-type]
            elif ltype in ("date", "timestamp"):
                mn = s.min()
                mx = s.max()
                entry["min"] = mn.isoformat() if hasattr(mn, "isoformat") else str(mn)
                entry["max"] = mx.isoformat() if hasattr(mx, "isoformat") else str(mx)
                date_coverage[cname] = {"min": entry["min"], "max": entry["max"]}
            elif ltype == "string" and n_unique <= 50:
                vc = s.drop_nulls().value_counts().sort("count", descending=True).head(5)
                entry["top_values"] = [
                    {"value": str(r[cname]), "count": int(r["count"])} for r in vc.to_dicts()
                ]

        profiles.append(entry)

    pii_cols = detect_pii_columns(list(df.columns), samples_by_col, col_type_map)
    masked_samples = mask_samples_for_ai(samples_by_col, pii_cols)

    for p in profiles:
        p["is_pii"] = p["name"] in pii_cols
        p["masked_samples"] = masked_samples.get(p["name"], [])

    preview_rows = [
        {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in row.items()}
        for row in df.head(20).to_dicts()
    ]

    return {
        "row_count": row_count,
        "column_count": len(df.columns),
        "duplicate_rows": dup_count,
        "date_coverage": date_coverage,
        "pii_columns": sorted(pii_cols),
        "quality_issues": quality_issues,
        "columns": profiles,
        "preview_rows": preview_rows,
    }
