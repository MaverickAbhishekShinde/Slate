from __future__ import annotations

from datetime import datetime, timezone

from slate_analytics.discovery.probes import build_discovery_probes
from slate_analytics.discovery.scoring import score_verified_result
from slate_analytics.models.catalog import ColumnCatalogEntry, DatasetCatalogSnapshot
from slate_analytics.models.result import (
    ExecutionMeta,
    ReliabilityInfo,
    VerifiedResult,
)
from slate_analytics.models.types import ColumnSchema


def _make_period_result(rows: list[dict]) -> VerifiedResult:
    return VerifiedResult(
        result_id="res_test",
        plan_id="plan_test",
        step_id="s3",
        output_name="out",
        dataset_version_id="v1",
        status="success",
        schema=[
            ColumnSchema(name="period", logical_type="date"),
            ColumnSchema(name="sum_amount", logical_type="float"),
            ColumnSchema(name="avg_amount", logical_type="float"),
            ColumnSchema(name="records", logical_type="integer"),
        ],
        preview_rows=rows,
        row_count=len(rows),
        reliability=ReliabilityInfo(n=len(rows), flags=[]),
        execution=ExecutionMeta(
            engine="duckdb",
            engine_version="2.0.1",
            duration_ms=1.0,
            rows_scanned=100,
            deterministic_config_hash="abc",
        ),
        content_hash="def",
        created_at=datetime.now(timezone.utc),
    )


def test_period_change_rejects_record_count_only_surge() -> None:
    # Total triples from 1000 to 3000 purely because records tripled (10 -> 30); avg is flat (100 -> 100)
    res = _make_period_result(
        [
            {"period": "2025-01-01", "sum_amount": 1000.0, "avg_amount": 100.0, "records": 10},
            {"period": "2025-02-01", "sum_amount": 3000.0, "avg_amount": 100.0, "records": 30},
        ]
    )
    scored = score_verified_result(res, "period_change")
    assert scored["score"] == 0.0
    assert "record-count-only" in scored["detail"]


def test_period_change_separates_count_and_avg_and_flags_non_adjacent_incomplete() -> None:
    # Adjacent complete periods: avg +50%, count +20%
    res_clean = _make_period_result(
        [
            {"period": "2025-01-01", "sum_amount": 1000.0, "avg_amount": 100.0, "records": 10},
            {"period": "2025-02-01", "sum_amount": 1800.0, "avg_amount": 150.0, "records": 12},
            {"period": "2025-03-01", "sum_amount": 1500.0, "avg_amount": 150.0, "records": 10},
        ]
    )
    sc_clean = score_verified_result(res_clean, "period_change")
    assert sc_clean["score"] > 0.25
    assert "Average changed +50.0%" in sc_clean["detail"]
    assert "record count changed +20.0%" in sc_clean["detail"]
    assert "Caveat" not in sc_clean["detail"]

    # Non-adjacent (Jan -> Mar, skipping Feb) + incomplete (records=3 vs median 20)
    res_caveat = _make_period_result(
        [
            {"period": "2025-01-01", "sum_amount": 300.0, "avg_amount": 100.0, "records": 3},
            {"period": "2025-03-01", "sum_amount": 3000.0, "avg_amount": 150.0, "records": 20},
            {"period": "2025-04-01", "sum_amount": 3000.0, "avg_amount": 150.0, "records": 20},
        ]
    )
    sc_caveat = score_verified_result(res_caveat, "period_change")
    assert sc_caveat["score"] > 0.0
    assert "non-adjacent periods (2 months apart)" in sc_caveat["detail"]
    assert "incomplete period sample" in sc_caveat["detail"]
    assert sc_caveat["reliability_factor"] < 1.0


def test_attribute_date_excluded_when_date_columns_empty() -> None:
    snap = DatasetCatalogSnapshot(
        dataset_id="ds_hr",
        dataset_version_id="v1",
        parquet_uri="/tmp/fake.parquet",
        ingest_checksum="abc",
        columns=[
            ColumnCatalogEntry(name="hire_date", logical_type="date"),
            ColumnCatalogEntry(name="salary", logical_type="float"),
            ColumnCatalogEntry(name="dept", logical_type="string"),
        ],
    )
    # When knowledge classifies hire_date as attribute_date, date_columns=[] is passed
    probes = build_discovery_probes(snap, date_columns=[])
    assert all(p.probe_kind != "period_change" for p in probes)
