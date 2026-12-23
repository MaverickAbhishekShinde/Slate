from __future__ import annotations

import re
from typing import Any

PII_NAME_PATTERNS = re.compile(
    r"(email|e_mail|mail|phone|mobile|tel|ssn|social_security|passport|credit_card|card_num|iban|account_num|routing|password|secret|token|national_id|tax_id|dob|birth_date|birthdate|home_address|street_address|address|ip_address)",
    re.IGNORECASE,
)
EMAIL_VALUE_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_VALUE_RE = re.compile(r"^\+?\d[\d\s\-\(\)]{7,}\d$")
SSN_VALUE_RE = re.compile(r"^\d{3}-\d{2}-\d{4}$")
DATE_LIKE_VALUE_RE = re.compile(
    r"^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[T\s]\d{1,2}:\d{2}(?::\d{2})?)?|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})$"
)


def detect_pii_columns(
    column_names: list[str],
    samples_by_col: dict[str, list[Any]],
    col_types: dict[str, str] | None = None,
) -> set[str]:
    pii: set[str] = set()
    types_map = col_types or {}
    for name in column_names:
        if PII_NAME_PATTERNS.search(name):
            pii.add(name)
            continue
        if types_map.get(name) in ("date", "timestamp"):
            continue
        vals = [str(v).strip() for v in samples_by_col.get(name, []) if v is not None]
        if not vals:
            continue
        # Never flag date-formatted values as phone numbers or IDs
        if all(DATE_LIKE_VALUE_RE.match(v) for v in vals):
            continue
        email_hits = sum(1 for v in vals if EMAIL_VALUE_RE.match(v))
        ssn_hits = sum(1 for v in vals if SSN_VALUE_RE.match(v))
        phone_hits = sum(
            1 for v in vals if PHONE_VALUE_RE.match(v) and not DATE_LIKE_VALUE_RE.match(v)
        )
        if email_hits / len(vals) >= 0.5 or ssn_hits / len(vals) >= 0.5 or phone_hits / len(vals) >= 0.6:
            pii.add(name)
    return pii


def mask_samples_for_ai(
    samples_by_col: dict[str, list[Any]],
    pii_columns: set[str],
) -> dict[str, list[Any]]:
    masked: dict[str, list[Any]] = {}
    for col, vals in samples_by_col.items():
        if col in pii_columns:
            masked[col] = ["[REDACTED]" if v is not None else None for v in vals]
        else:
            masked[col] = vals
    return masked
