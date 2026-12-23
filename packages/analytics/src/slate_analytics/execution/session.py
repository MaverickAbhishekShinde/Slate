from __future__ import annotations

import duckdb

from slate_analytics.compiler.duckdb_sql import quote_ident
from slate_analytics.models.config import DeterministicConfig, ResourceLimits
from slate_analytics.ports.resource_enforcer import ResourceEnforcer


class DuckDBSession:
    """Ephemeral isolated DuckDB connection configured for deterministic execution."""

    def __init__(
        self,
        deterministic_config: DeterministicConfig,
        resource_limits: ResourceLimits,
        enforcer: ResourceEnforcer | None = None,
    ) -> None:
        self.deterministic_config = deterministic_config
        self.resource_limits = resource_limits
        self.enforcer = enforcer or ResourceEnforcer()
        self.conn: duckdb.DuckDBPyConnection | None = None

    def __enter__(self) -> duckdb.DuckDBPyConnection:
        self.conn = duckdb.connect(":memory:")
        threads = self.deterministic_config.duckdb_threads
        mem_limit = self.enforcer.effective_memory_limit(self.resource_limits)
        self.conn.execute(f"SET threads TO {int(threads)}")
        self.conn.execute(f"SET memory_limit = '{mem_limit}'")
        self.conn.execute("SET preserve_insertion_order = true")
        return self.conn

    def __exit__(self, exc_type, exc, tb) -> None:  # type: ignore[no-untyped-def]
        if self.conn is not None:
            try:
                self.conn.close()
            finally:
                self.conn = None


def register_parquet_view(conn: duckdb.DuckDBPyConnection, view_name: str, parquet_uri: str) -> None:
    local_path = parquet_uri.removeprefix("file://")
    conn.read_parquet(local_path).create_view(view_name, replace=True)
