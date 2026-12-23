from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl
import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq

CURRENCY_RE = re.compile(r"^[\s\(\-\+]*[\$€£₹¥]?\s*[\d,]+(?:\.\d+)?\s*%?\)?$")
DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%m/%d/%Y",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d %b %Y",
    "%d %B %Y",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _sanitize_col_name(raw: Any, idx: int, seen: set[str]) -> str:
    s = "" if raw is None else str(raw).strip()
    if not s:
        s = f"column_{idx + 1}"
    # Keep readable snake-like names while removing control chars
    s = re.sub(r"\s+", "_", s)
    s = re.sub(r"[^\w\-\.]", "", s).strip("_")
    if not s:
        s = f"column_{idx + 1}"
    base = s
    k = 2
    while s in seen:
        s = f"{base}_{k}"
        k += 1
    seen.add(s)
    return s


def _is_blank_row(row: list[Any]) -> bool:
    return all(c is None or str(c).strip() == "" for c in row)


def _detect_header_row(rows: list[list[Any]]) -> tuple[int, list[dict[str, str]]]:
    """Detect the real header row, skipping title/banner and blank rows."""
    changes: list[dict[str, str]] = []
    if not rows:
        return 0, changes

    non_empty_counts = [sum(1 for c in r if c is not None and str(c).strip() != "") for r in rows[:20]]
    max_width = max(non_empty_counts) if non_empty_counts else 0
    if max_width == 0:
        return 0, changes

    threshold = max(2, int(max_width * 0.6))
    for i, count in enumerate(non_empty_counts):
        if count >= threshold:
            # Prefer a row with mostly string headers
            vals = [c for c in rows[i] if c is not None and str(c).strip() != ""]
            str_ratio = sum(1 for v in vals if not _looks_pure_number(v)) / max(len(vals), 1)
            if str_ratio >= 0.5 or i == len(non_empty_counts) - 1:
                if i > 0:
                    skipped = [r for r in rows[:i] if not _is_blank_row(r)]
                    if skipped:
                        changes.append(
                            {
                                "kind": "title_rows_skipped",
                                "column": "",
                                "message": f"Skipped {i} row(s) above the detected header row (row {i + 1}).",
                            }
                        )
                return i, changes
    return 0, changes


def _looks_pure_number(val: Any) -> bool:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return True
    s = str(val).strip().replace(",", "")
    try:
        float(s)
        return True
    except ValueError:
        return False


def _parse_numeric_str(raw: str) -> tuple[float | int | None, bool, bool]:
    """Try parsing a numeric string that may contain currency, commas, (), or %.

    Returns: (value, was_cleaned, is_percent)
    """
    s = raw.strip()
    if s == "" or s.lower() in ("n/a", "na", "null", "none", "-", "--"):
        return None, False, False
    cleaned = False
    is_pct = False
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1].strip()
        cleaned = True
    for sym in ("$", "€", "£", "₹", "¥"):
        if sym in s:
            s = s.replace(sym, "")
            cleaned = True
    if s.endswith("%"):
        is_pct = True
        s = s[:-1].strip()
        cleaned = True
    if "," in s:
        s = s.replace(",", "")
        cleaned = True
    s = s.strip()
    try:
        val = float(s)
        if neg:
            val = -val
        if is_pct:
            return val / 100.0, True, True
        if "." not in s and not cleaned:
            return int(s) * (-1 if neg else 1), False, False
        if "." not in s and val.is_integer():
            return int(val), cleaned, False
        return val, cleaned, False
    except ValueError:
        return None, False, False


def _parse_date_str(raw: str) -> str | None:
    s = raw.strip()
    if not s:
        return None
    for fmt in DATE_FORMATS:
        try:
            dt = datetime.strptime(s, fmt)
            return dt.date().isoformat()
        except ValueError:
            continue
    return None


def _coerce_column(
    name: str,
    values: list[Any],
    override_type: str | None = None,
) -> tuple[list[Any], str, list[dict[str, str]]]:
    """Infer or apply logical type for a column and record cleaning changes."""
    changes: list[dict[str, str]] = []
    non_null_raw = [v for v in values if v is not None and str(v).strip() != ""]
    if not non_null_raw:
        return [None] * len(values), override_type or "string", changes

    total_nn = len(non_null_raw)

    # Check if already native datetime/date/bool/number from Excel
    def infer() -> str:
        if all(isinstance(v, bool) for v in non_null_raw):
            return "boolean"
        if all(isinstance(v, datetime) for v in non_null_raw):
            return "date"
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in non_null_raw):
            if all(isinstance(v, int) or (isinstance(v, float) and v.is_integer()) for v in non_null_raw):
                return "integer"
            return "float"

        str_vals = [str(v).strip() for v in non_null_raw]
        num_hits = 0
        has_float = False
        cleaned_hits = 0
        for s in str_vals:
            pv, was_cleaned, _ = _parse_numeric_str(s)
            if pv is not None:
                num_hits += 1
                if isinstance(pv, float):
                    has_float = True
                if was_cleaned:
                    cleaned_hits += 1
        if num_hits / total_nn >= 0.85:
            return "float" if has_float or cleaned_hits else "integer"

        date_hits = sum(1 for v in non_null_raw if isinstance(v, datetime) or _parse_date_str(str(v)) is not None)
        if date_hits / total_nn >= 0.85:
            return "date"

        bool_vals = {"true", "false", "yes", "no", "1", "0"}
        if all(str(v).strip().lower() in bool_vals for v in non_null_raw):
            return "boolean"
        return "string"

    target = override_type or infer()

    if target in ("integer", "float", "decimal"):
        out: list[Any] = []
        cleaned_count = 0
        bad_count = 0
        for v in values:
            if v is None or str(v).strip() == "":
                out.append(None)
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out.append(int(v) if target == "integer" else float(v))
                continue
            pv, was_cleaned, _ = _parse_numeric_str(str(v))
            if pv is None:
                out.append(None)
                bad_count += 1
            else:
                if was_cleaned:
                    cleaned_count += 1
                out.append(int(round(pv)) if target == "integer" else float(pv))
        if cleaned_count:
            changes.append(
                {
                    "kind": "numeric_text_cleaned",
                    "column": name,
                    "message": f"Cleaned {cleaned_count} formatted number(s) (currency symbols, commas, or %) in '{name}'.",
                }
            )
        if bad_count:
            changes.append(
                {
                    "kind": "unreadable_values_nulled",
                    "column": name,
                    "message": f"Could not parse {bad_count} value(s) as number in '{name}'; set to null.",
                }
            )
        return out, target, changes

    if target == "date":
        out = []
        bad_count = 0
        formats_seen: set[str] = set()
        for v in values:
            if v is None or str(v).strip() == "":
                out.append(None)
                continue
            if isinstance(v, datetime):
                out.append(v.date())
                formats_seen.add("excel_datetime")
                continue
            s = str(v).strip()
            parsed_iso = _parse_date_str(s)
            if parsed_iso:
                out.append(datetime.strptime(parsed_iso, "%Y-%m-%d").date())
                if "/" in s:
                    formats_seen.add("slash")
                elif "-" in s:
                    formats_seen.add("iso_or_dash")
                else:
                    formats_seen.add("text_month")
            else:
                out.append(None)
                bad_count += 1
        if len(formats_seen) > 1:
            changes.append(
                {
                    "kind": "mixed_dates_normalized",
                    "column": name,
                    "message": f"Normalized mixed date formats in '{name}' to ISO dates.",
                }
            )
        if bad_count:
            changes.append(
                {
                    "kind": "unreadable_values_nulled",
                    "column": name,
                    "message": f"Could not parse {bad_count} value(s) as date in '{name}'; set to null.",
                }
            )
        return out, "date", changes

    if target == "boolean":
        out = []
        for v in values:
            if v is None or str(v).strip() == "":
                out.append(None)
            elif isinstance(v, bool):
                out.append(v)
            else:
                s = str(v).strip().lower()
                if s in ("true", "yes", "1"):
                    out.append(True)
                elif s in ("false", "no", "0"):
                    out.append(False)
                else:
                    out.append(None)
        return out, "boolean", changes

    # string
    out = [None if v is None or str(v).strip() == "" else str(v).strip() for v in values]
    return out, "string", changes


def list_excel_sheets(path: Path) -> list[str]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def _read_raw_rows(raw_path: Path, file_format: str, sheet_name: str | None = None) -> tuple[list[list[Any]], list[str], str | None]:
    if file_format in ("xlsx", "xlsm", "xls"):
        wb = openpyxl.load_workbook(raw_path, read_only=True, data_only=True)
        try:
            sheets = list(wb.sheetnames)
            chosen = sheet_name if (sheet_name and sheet_name in sheets) else sheets[0]
            ws = wb[chosen]
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            return rows, sheets, chosen
        finally:
            wb.close()

    # CSV with encoding fallback
    raw_bytes = raw_path.read_bytes()
    text: str | None = None
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw_bytes.decode("utf-8", errors="replace")

    reader = csv.reader(io.StringIO(text))
    rows = [list(r) for r in reader]
    return rows, [], None


def ingest_file_to_parquet(
    raw_path: Path,
    parquet_path: Path,
    file_format: str,
    sheet_name: str | None = None,
    type_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Parse messy CSV/Excel file, normalize columns, write Parquet, and log every change."""
    raw_rows, available_sheets, chosen_sheet = _read_raw_rows(raw_path, file_format, sheet_name)
    if not raw_rows:
        raise ValueError("The uploaded file appears to be empty.")

    header_idx, header_changes = _detect_header_row(raw_rows)
    header_raw = raw_rows[header_idx]
    data_rows_raw = raw_rows[header_idx + 1 :]

    # Trim completely blank trailing/interior rows
    blank_count = 0
    data_rows: list[list[Any]] = []
    for r in data_rows_raw:
        if _is_blank_row(r):
            blank_count += 1
            continue
        data_rows.append(r)

    changes: list[dict[str, str]] = list(header_changes)
    if blank_count:
        changes.append(
            {
                "kind": "blank_rows_skipped",
                "column": "",
                "message": f"Skipped {blank_count} blank row(s).",
            }
        )

    width = max(len(header_raw), max((len(r) for r in data_rows), default=0))
    seen_names: set[str] = set()
    col_names = [
        _sanitize_col_name(header_raw[i] if i < len(header_raw) else None, i, seen_names)
        for i in range(width)
    ]

    overrides = type_overrides or {}
    pa_arrays: list[pa.Array] = []
    columns_meta: list[dict[str, str]] = []

    for i, cname in enumerate(col_names):
        col_vals = [r[i] if i < len(r) else None for r in data_rows]
        coerced, ltype, col_changes = _coerce_column(cname, col_vals, overrides.get(cname))
        changes.extend(col_changes)

        if ltype == "integer":
            arr = pa.array(coerced, type=pa.int64())
        elif ltype in ("float", "decimal"):
            arr = pa.array(coerced, type=pa.float64())
            ltype = "float" if ltype == "float" else "decimal"
        elif ltype == "date":
            arr = pa.array(coerced, type=pa.date32())
        elif ltype == "boolean":
            arr = pa.array(coerced, type=pa.bool_())
        else:
            arr = pa.array(coerced, type=pa.string())

        pa_arrays.append(arr)
        columns_meta.append({"name": cname, "logical_type": ltype})

    table = pa.table({c["name"]: arr for c, arr in zip(columns_meta, pa_arrays)})
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, parquet_path)

    checksum = _sha256_file(parquet_path)
    return {
        "parquet_uri": str(parquet_path),
        "ingest_checksum": checksum,
        "row_count": table.num_rows,
        "columns": columns_meta,
        "changes": changes,
        "available_sheets": available_sheets,
        "sheet_name": chosen_sheet,
    }
