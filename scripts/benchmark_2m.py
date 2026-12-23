from __future__ import annotations

import tempfile
import time
from pathlib import Path

import duckdb

from slate_analytics import (
    ColumnCatalogEntry,
    DatasetCatalogSnapshot,
    DeterministicConfig,
    ExecutionPlan,
    ExecutionStep,
    LocalDatasetResolver,
    OutputDecl,
    execute_plan,
)
from slate_analytics.canonical.hash import sha256_hex
from slate_analytics.models.plan import DatasetInputRef, StepInputRef


def main() -> None:
    rows = 2_000_000
    with tempfile.TemporaryDirectory() as tmp:
        pq_path = Path(tmp) / "bench_2m.parquet"
        t_gen0 = time.perf_counter()
        con = duckdb.connect(":memory:")
        con.execute(
            f"""
            COPY (
                SELECT
                    i AS id,
                    ['North', 'South', 'East', 'West', 'Central'][(i % 5) + 1] AS region,
                    DATE '2024-01-01' + CAST(i % 365 AS INTEGER) AS observed_date,
                    CAST((i * 17) % 1000 AS DOUBLE) / 10.0 AS metric_a,
                    CAST((i * 31) % 500 AS DOUBLE) / 5.0 AS metric_b
                FROM range({rows}) t(i)
            ) TO '{pq_path}' (FORMAT PARQUET)
            """
        )
        con.close()
        t_gen = time.perf_counter() - t_gen0
        size_mb = pq_path.stat().st_size / (1024 * 1024)
        print(f"Generated {rows:,} rows Parquet ({size_mb:.1f} MB) in {t_gen:.2f}s")

        resolver = LocalDatasetResolver(tmp)
        snap = DatasetCatalogSnapshot(
            dataset_id="bench",
            dataset_version_id="v1",
            parquet_uri=str(pq_path),
            ingest_checksum=sha256_hex(b"bench_2m"),
            columns=[
                ColumnCatalogEntry(name="id", logical_type="integer"),
                ColumnCatalogEntry(name="region", logical_type="string"),
                ColumnCatalogEntry(name="observed_date", logical_type="date"),
                ColumnCatalogEntry(name="metric_a", logical_type="float"),
                ColumnCatalogEntry(name="metric_b", logical_type="float"),
            ],
        )
        resolver.register(snap)

        tests = [
            (
                "Grouped Aggregate (sum/mean/count by region)",
                ExecutionPlan(
                    plan_id="b1",
                    dataset_id="bench",
                    dataset_version_id="v1",
                    deterministic_config=DeterministicConfig(duckdb_threads=4),
                    steps=[
                        ExecutionStep(
                            step_id="s1",
                            op="aggregate",
                            params={
                                "group_keys": ["region"],
                                "aggregations": [
                                    {"fn": "count_rows", "alias": "n"},
                                    {"fn": "sum", "column": "metric_a", "alias": "sum_a"},
                                    {"fn": "mean", "column": "metric_b", "alias": "avg_b"},
                                ],
                            },
                            input=DatasetInputRef(),
                            output_name="out",
                        )
                    ],
                    outputs=[OutputDecl(name="out", from_step="s1")],
                ),
            ),
            (
                "Time Bucket (month) + Aggregate + Share",
                ExecutionPlan(
                    plan_id="b2",
                    dataset_id="bench",
                    dataset_version_id="v1",
                    deterministic_config=DeterministicConfig(duckdb_threads=4),
                    steps=[
                        ExecutionStep(
                            step_id="s1",
                            op="time_bucket",
                            params={"column": "observed_date", "grain": "month", "output_column": "month"},
                            input=DatasetInputRef(),
                            output_name="b",
                        ),
                        ExecutionStep(
                            step_id="s2",
                            op="aggregate",
                            params={
                                "group_keys": ["month"],
                                "aggregations": [{"fn": "sum", "column": "metric_a", "alias": "total_a"}],
                            },
                            input=StepInputRef(step_id="s1"),
                            depends_on=["s1"],
                            output_name="a",
                        ),
                        ExecutionStep(
                            step_id="s3",
                            op="share",
                            params={"value_column": "total_a", "share_column": "share_pct", "as_percent": True},
                            input=StepInputRef(step_id="s2"),
                            depends_on=["s2"],
                            output_name="out",
                        ),
                    ],
                    outputs=[OutputDecl(name="out", from_step="s3")],
                ),
            ),
            (
                "Pearson Correlation (2M pairs)",
                ExecutionPlan(
                    plan_id="b3",
                    dataset_id="bench",
                    dataset_version_id="v1",
                    deterministic_config=DeterministicConfig(duckdb_threads=4),
                    steps=[
                        ExecutionStep(
                            step_id="s1",
                            op="correlation",
                            params={"columns": ["metric_a", "metric_b"], "min_n": 30},
                            input=DatasetInputRef(),
                            output_name="out",
                        )
                    ],
                    outputs=[OutputDecl(name="out", from_step="s1")],
                ),
            ),
        ]

        for label, plan in tests:
            t0 = time.perf_counter()
            resp = execute_plan(plan, resolver)
            dt = (time.perf_counter() - t0) * 1000.0
            print(f"- {label}: {dt:.1f} ms (rows_out={resp.results[0].row_count})")


if __name__ == "__main__":
    main()
