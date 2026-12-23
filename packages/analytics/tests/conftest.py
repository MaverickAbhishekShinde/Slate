from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from slate_analytics.canonical.hash import sha256_hex
from slate_analytics.models.catalog import ColumnCatalogEntry, DatasetCatalogSnapshot
from slate_analytics.ports.dataset_resolver import LocalDatasetResolver


@pytest.fixture()
def weather_dataset(tmp_path: Path) -> tuple[LocalDatasetResolver, DatasetCatalogSnapshot]:
    parquet_path = tmp_path / "weather.parquet"
    table = pa.table(
        {
            "station_id": ["S1", "S1", "S2", "S2", "S3", "S3"],
            "region": ["North", "North", "South", "South", "North", "South"],
            "observed_at": [
                date(2025, 1, 15),
                date(2025, 2, 15),
                date(2025, 1, 15),
                date(2025, 2, 15),
                date(2025, 3, 15),
                date(2025, 3, 15),
            ],
            "temp_c": [10.0, 12.0, 20.0, 22.0, 14.0, 24.0],
            "rain_mm": [50.0, 30.0, 10.0, 0.0, 40.0, 20.0],
            "reading_count": [100, 120, 80, 90, 110, 70],
            "amount_dec": pa.array(
                [
                    Decimal("10.50"),
                    Decimal("20.25"),
                    Decimal("30.00"),
                    Decimal("40.75"),
                    Decimal("50.00"),
                    Decimal("60.50"),
                ],
                type=pa.decimal128(18, 2),
            ),
            "note": ["clear sky", "cloudy", "sunny day", "dry heat", "rainy", "breezy"],
        }
    )
    pq.write_table(table, parquet_path)
    checksum = sha256_hex(parquet_path.read_bytes())

    resolver = LocalDatasetResolver(tmp_path)
    snap = DatasetCatalogSnapshot(
        dataset_id="ds_weather",
        dataset_version_id="v1",
        parquet_uri=str(parquet_path),
        ingest_checksum=checksum,
        columns=[
            ColumnCatalogEntry(name="station_id", logical_type="string"),
            ColumnCatalogEntry(name="region", logical_type="string"),
            ColumnCatalogEntry(name="observed_at", logical_type="date"),
            ColumnCatalogEntry(name="temp_c", logical_type="float"),
            ColumnCatalogEntry(name="rain_mm", logical_type="float"),
            ColumnCatalogEntry(name="reading_count", logical_type="integer"),
            ColumnCatalogEntry(name="amount_dec", logical_type="decimal"),
            ColumnCatalogEntry(name="note", logical_type="string"),
        ],
    )
    resolver.register(snap)
    return resolver, snap
