from __future__ import annotations

from slate_api.knowledge.pii import detect_pii_columns, mask_samples_for_ai


def test_dates_never_flagged_as_pii_and_phones_are_masked() -> None:
    cols = ["Order_Date", "match_date", "contact_num", "alt_phone"]
    samples = {
        "Order_Date": ["2025-02-03", "2025-02-04", "2025-02-05"],
        "match_date": ["03/02/2025", "15-04-2025", "2025/05/01"],
        "contact_num": ["+1-555-010-0001", "+1-555-010-0002", "+1-555-010-0003"],
        "alt_phone": ["(555) 234-5678", "555-987-6543", "9876543210"],
    }
    # Even without col_types, date strings must not match phone patterns
    pii_no_types = detect_pii_columns(cols, samples)
    assert "Order_Date" not in pii_no_types
    assert "match_date" not in pii_no_types
    assert "contact_num" in pii_no_types
    assert "alt_phone" in pii_no_types

    # With col_types, date columns are also explicitly excluded
    pii_with_types = detect_pii_columns(
        cols, samples, {"Order_Date": "date", "match_date": "date", "contact_num": "string", "alt_phone": "string"}
    )
    assert "Order_Date" not in pii_with_types
    assert "match_date" not in pii_with_types
    assert "contact_num" in pii_with_types
    assert "alt_phone" in pii_with_types

    masked = mask_samples_for_ai(samples, pii_with_types)
    assert masked["Order_Date"] == samples["Order_Date"]
    assert all(v == "[REDACTED]" for v in masked["contact_num"])
    assert all(v == "[REDACTED]" for v in masked["alt_phone"])
