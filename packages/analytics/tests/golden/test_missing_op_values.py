from __future__ import annotations

import math
import statistics
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from slate_analytics.canonical.hash import sha256_hex
from slate_analytics.models.catalog import ColumnCatalogEntry, DatasetCatalogSnapshot
from slate_analytics.models.plan import (
    DatasetInputRef,
    ExecutionPlan,
    ExecutionStep,
    OutputDecl,
)
from slate_analytics.ports.dataset_resolver import LocalDatasetResolver
from slate_analytics.service.analytics_service import execute_plan


def test_select_projection_and_alias_values(weather_dataset) -> None:
    resolver, snap = weather_dataset
    plan = ExecutionPlan(
        plan_id="p_select",
        dataset_id=snap.dataset_id,
        dataset_version_id=snap.dataset_version_id,
        steps=[
            ExecutionStep(
                step_id="s1",
                op="select",
                params={
                    "columns": [
                        {"name": "station_id"},
                        {"name": "temp_c", "alias": "temperature"},
                    ]
                },
                input=DatasetInputRef(),
                output_name="out",
            )
        ],
        outputs=[OutputDecl(name="out", from_step="s1")],
    )
    r = execute_plan(plan, resolver).results[0]
    assert [c.name for c in r.schema_] == ["station_id", "temperature"]
    assert r.row_count == 6
    assert r.preview_rows[0] == {"station_id": "S1", "temperature": 10.0}
    assert r.preview_rows[5] == {"station_id": "S3", "temperature": 24.0}


def test_distribution_exact_values(weather_dataset) -> None:
    resolver, snap = weather_dataset
    # Histogram: temp_c values [10, 12, 14, 20, 22, 24], 2 bins -> [10, 17), [17, 24]
    plan = ExecutionPlan(
        plan_id="p_dist_exact",
        dataset_id=snap.dataset_id,
        dataset_version_id=snap.dataset_version_id,
        steps=[
            ExecutionStep(
                step_id="h1",
                op="distribution",
                params={"column": "temp_c", "kind": "histogram", "max_bins": 2},
                input=DatasetInputRef(),
                output_name="hist",
            ),
            ExecutionStep(
                step_id="v1",
                op="distribution",
                params={"column": "region", "kind": "value_counts"},
                input=DatasetInputRef(),
                output_name="vc",
            ),
        ],
        outputs=[
            OutputDecl(name="hist", from_step="h1"),
            OutputDecl(name="vc", from_step="v1"),
        ],
    )
    res = {r.output_name: r for r in execute_plan(plan, resolver).results}
    hist_rows = res["hist"].preview_rows
    assert len(hist_rows) == 2
    assert hist_rows[0]["bin_start"] == pytest.approx(10.0)
    assert hist_rows[0]["bin_end"] == pytest.approx(17.0)
    assert hist_rows[0]["count"] == 3
    assert hist_rows[0]["density"] == pytest.approx(0.5)
    assert hist_rows[1]["count"] == 3
    assert hist_rows[1]["density"] == pytest.approx(0.5)

    vc_rows = res["vc"].preview_rows
    assert vc_rows[0] == {"value": "North", "count": 3, "share": pytest.approx(0.5)}
    assert vc_rows[1] == {"value": "South", "count": 3, "share": pytest.approx(0.5)}


def test_correlation_exact_value(tmp_path: Path) -> None:
    pq_path = tmp_path / "corr.parquet"
    xs = [float(i) for i in range(1, 11)]
    ys = [2.0 * x + 5.0 for x in xs]  # perfect +1.0 correlation
    pq.write_table(pa.table({"x": xs, "y": ys}), pq_path)
    resolver = LocalDatasetResolver(tmp_path)
    snap = DatasetCatalogSnapshot(
        dataset_id="ds_c",
        dataset_version_id="v1",
        parquet_uri=str(pq_path),
        ingest_checksum=sha256_hex(pq_path.read_bytes()),
        columns=[
            ColumnCatalogEntry(name="x", logical_type="float"),
            ColumnCatalogEntry(name="y", logical_type="float"),
        ],
    )
    resolver.register(snap)

    plan = ExecutionPlan(
        plan_id="p_corr_exact",
        dataset_id="ds_c",
        dataset_version_id="v1",
        steps=[
            ExecutionStep(
                step_id="s1",
                op="correlation",
                params={"columns": ["x", "y"], "min_n": 5},
                input=DatasetInputRef(),
                output_name="out",
            )
        ],
        outputs=[OutputDecl(name="out", from_step="s1")],
    )
    r = execute_plan(plan, resolver).results[0]
    assert r.preview_rows[0]["a"] == "x"
    assert r.preview_rows[0]["b"] == "y"
    assert r.preview_rows[0]["n"] == 10
    assert r.preview_rows[0]["coefficient"] == pytest.approx(1.0)


def test_anomaly_score_exact_outlier_values(tmp_path: Path) -> None:
    pq_path = tmp_path / "anom.parquet"
    vals = [10.0] * 19 + [100.0]  # clear outlier at 100.0
    pq.write_table(pa.table({"id": list(range(20)), "val": vals}), pq_path)
    resolver = LocalDatasetResolver(tmp_path)
    snap = DatasetCatalogSnapshot(
        dataset_id="ds_a",
        dataset_version_id="v1",
        parquet_uri=str(pq_path),
        ingest_checksum=sha256_hex(pq_path.read_bytes()),
        columns=[
            ColumnCatalogEntry(name="id", logical_type="integer"),
            ColumnCatalogEntry(name="val", logical_type="float"),
        ],
    )
    resolver.register(snap)

    plan = ExecutionPlan(
        plan_id="p_anom_exact",
        dataset_id="ds_a",
        dataset_version_id="v1",
        steps=[
            ExecutionStep(
                step_id="s1",
                op="anomaly_score",
                params={"column": "val", "method": "zscore", "z_threshold": 3.0},
                input=DatasetInputRef(),
                output_name="out",
            )
        ],
        outputs=[OutputDecl(name="out", from_step="s1")],
    )
    r = execute_plan(plan, resolver).results[0]
    expected_mean = statistics.mean(vals)
    expected_std = statistics.stdev(vals)
    expected_z = (100.0 - expected_mean) / expected_std
    outlier = [row for row in r.preview_rows if row["id"] == 19][0]
    normal = [row for row in r.preview_rows if row["id"] == 0][0]
    assert outlier["is_anomaly"] is True
    assert outlier["anomaly_zscore"] == pytest.approx(expected_z, rel=1e-5)
    assert normal["is_anomaly"] is False


def test_describe_exact_values(weather_dataset) -> None:
    resolver, snap = weather_dataset
    plan = ExecutionPlan(
        plan_id="p_desc_exact",
        dataset_id=snap.dataset_id,
        dataset_version_id=snap.dataset_version_id,
        steps=[
            ExecutionStep(
                step_id="s1",
                op="describe",
                params={"columns": ["temp_c", "region"]},
                input=DatasetInputRef(),
                output_name="out",
            )
        ],
        outputs=[OutputDecl(name="out", from_step="s1")],
    )
    r = execute_plan(plan, resolver).results[0]
    by_col = {row["column"]: row for row in r.preview_rows}
    t_row = by_col["temp_c"]
    assert t_row["n"] == 6
    assert t_row["null_rate"] == pytest.approx(0.0)
    assert t_row["distinct_count"] == 6
    assert t_row["mean"] == pytest.approx(17.0)
    assert t_row["median"] == pytest.approx(17.0)
    assert float(t_row["min"]) == pytest.approx(10.0)
    assert float(t_row["max"]) == pytest.approx(24.0)

    reg_row = by_col["region"]
    assert reg_row["n"] == 6
    assert reg_row["distinct_count"] == 2
    assert reg_row["mean"] is None
    assert reg_row["min"] == "North"
    assert reg_row["max"] == "South"
