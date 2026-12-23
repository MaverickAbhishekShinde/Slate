from __future__ import annotations

import time
import uuid
from typing import Any

import duckdb

from slate_analytics.canonical.hash import canonical_json, sha256_hex
from slate_analytics.canonical.result import result_content_hash
from slate_analytics.compiler.duckdb_sql import quote_ident
from slate_analytics.compiler.step_compiler import compile_step
from slate_analytics.execution.materializer import rows_to_dicts
from slate_analytics.execution.session import DuckDBSession, register_parquet_view
from slate_analytics.models.errors import ErrorCode, SlateAnalyticsError
from slate_analytics.models.plan import ExecutionPlan
from slate_analytics.models.result import (
    DataRef,
    ExecutePlanResponse,
    ExecutionMeta,
    ReliabilityFlag,
    ReliabilityInfo,
    VerifiedResult,
    WarningItem,
)
from slate_analytics.models.types import ColumnSchema, RelationSchema, map_duckdb_type
from slate_analytics.ops.registry import OpRegistry, build_default_registry
from slate_analytics.ports.resource_enforcer import ResourceEnforcer
from slate_analytics.provenance.builder import build_provenance
from slate_analytics.validation.context import ValidationResult

PREVIEW_MAX_DEFAULT = 500
SMALL_N_THRESHOLD = 20
HIGH_MISSING_THRESHOLD = 0.2


class DuckDBExecutor:
    """Sole plan executor for SLATE Analytics Engine v1."""

    def __init__(
        self,
        registry: OpRegistry | None = None,
        enforcer: ResourceEnforcer | None = None,
    ) -> None:
        self.registry = registry or build_default_registry()
        self.enforcer = enforcer or ResourceEnforcer()

    def execute(
        self,
        plan: ExecutionPlan,
        validation: ValidationResult,
    ) -> ExecutePlanResponse:
        if not validation.valid or validation.catalog is None:
            raise SlateAnalyticsError(
                code=ErrorCode.PLAN_INVALID,
                message="Attempted to execute an invalid plan",
                user_message="Cannot run an invalid analytical plan.",
            )

        catalog = validation.catalog
        t0 = time.perf_counter()
        timeout_s = self.enforcer.effective_timeout_seconds(plan.resource_limits)
        det_hash = sha256_hex(canonical_json(plan.deterministic_config.model_dump(mode="json")))
        engine_version = duckdb.__version__

        step_view_map: dict[str, str] = {}
        step_warnings: dict[str, list[WarningItem]] = {}
        step_stats_notes: dict[str, dict[str, Any]] = {}
        step_by_id = {s.step_id: s for s in validation.ordered_steps}
        results: list[VerifiedResult] = []

        try:
            with DuckDBSession(plan.deterministic_config, plan.resource_limits, self.enforcer) as conn:
                register_parquet_view(conn, "dataset", catalog.parquet_uri)
                rows_scanned_row = conn.execute('SELECT COUNT(*) FROM "dataset"').fetchone()
                rows_scanned = int(rows_scanned_row[0]) if rows_scanned_row else 0

                for step in validation.ordered_steps:
                    if time.perf_counter() - t0 > timeout_s:
                        raise SlateAnalyticsError(
                            code=ErrorCode.TIMEOUT,
                            message=f"Plan exceeded timeout of {timeout_s:.2f}s",
                            user_message="The analysis took too long to finish. Try narrowing your filters.",
                        )

                    in_schema = validation.step_input_schemas[step.step_id]
                    compiled = compile_step(
                        step=step,
                        registry=self.registry,
                        input_schema=in_schema,
                        step_view_map=step_view_map,
                        deterministic_config=plan.deterministic_config,
                        resource_limits=plan.resource_limits,
                    )

                    view_name = f"__step_{step.step_id}"
                    if compiled.params:
                        cur = conn.execute(compiled.sql, compiled.params)
                        arrow_tbl = cur.to_arrow_table()
                        conn.register(view_name, arrow_tbl)
                    else:
                        conn.execute(
                            f"CREATE OR REPLACE TEMP TABLE {quote_ident(view_name)} AS {compiled.sql}"
                        )
                    step_view_map[step.step_id] = view_name
                    step_warnings[step.step_id] = [
                        WarningItem(
                            code=w.get("code") or "warning",
                            message=w.get("message") or "",
                            column=w.get("column"),
                        )
                        for w in compiled.warnings
                    ]
                    step_stats_notes[step.step_id] = dict(compiled.stats_notes)

                for out_decl in plan.outputs:
                    step = step_by_id[out_decl.from_step]
                    view_name = step_view_map[step.step_id]
                    step_t0 = time.perf_counter()

                    count_row = conn.execute(
                        f"SELECT COUNT(*) FROM {quote_ident(view_name)}"
                    ).fetchone()
                    row_count = int(count_row[0]) if count_row else 0

                    if row_count == 0 and step.on_empty == "fail":
                        raise SlateAnalyticsError(
                            code=ErrorCode.EMPTY_INPUT,
                            message=f"Step '{step.step_id}' produced 0 rows and on_empty='fail'",
                            user_message="No matching rows were found for this analysis.",
                        )

                    # Read physical DuckDB schema for authoritative column names/types
                    desc_rows = conn.execute(f"DESCRIBE {quote_ident(view_name)}").fetchall()
                    out_schema = validation.step_schemas.get(step.step_id, RelationSchema())
                    schema_cols: list[ColumnSchema] = []
                    for r in desc_rows:
                        col_name = str(r[0])
                        planned_type = out_schema.get_type(col_name)
                        logical_type = planned_type if planned_type and planned_type != "unknown" else map_duckdb_type(str(r[1]))
                        schema_cols.append(ColumnSchema(name=col_name, logical_type=logical_type))

                    preview_cap = min(PREVIEW_MAX_DEFAULT, plan.resource_limits.max_result_rows)
                    cur = conn.execute(
                        f"SELECT * FROM {quote_ident(view_name)} LIMIT ?",
                        [preview_cap],
                    )
                    col_names = [d[0] for d in cur.description]
                    raw_rows = cur.fetchall()
                    preview_rows = rows_to_dicts(col_names, raw_rows)

                    warnings = list(step_warnings.get(step.step_id, []))
                    stats_notes = dict(step_stats_notes.get(step.step_id, {}))

                    flags: list[ReliabilityFlag] = []
                    if step.op == "correlation":
                        sample_ns = [
                            int(r["n"]) for r in preview_rows if isinstance(r.get("n"), (int, float))
                        ]
                        if sample_ns and min(sample_ns) < SMALL_N_THRESHOLD:
                            flags.append("small_n")
                    elif step.op == "percentile" and not (step.params.get("group_keys") or []):
                        sample_ns = [
                            int(r["n"]) for r in preview_rows if isinstance(r.get("n"), (int, float))
                        ]
                        if sample_ns and min(sample_ns) < SMALL_N_THRESHOLD:
                            flags.append("small_n")
                    elif 0 < row_count < SMALL_N_THRESHOLD and step.op == "aggregate":
                        flags.append("small_n")

                    # Check missing rate across preview rows for numeric warnings
                    missing_rate: float | None = None
                    if preview_rows and col_names:
                        total_cells = len(preview_rows) * len(col_names)
                        null_cells = sum(
                            1 for row in preview_rows for v in row.values() if v is None
                        )
                        missing_rate = round(null_cells / total_cells, 4) if total_cells else 0.0
                        if missing_rate > HIGH_MISSING_THRESHOLD:
                            flags.append("high_missing")

                    if step.op == "correlation":
                        stats_notes["correlation_is_not_causation"] = True
                    if step.op == "anomaly_score":
                        stats_notes["non_gaussian_caution"] = True
                        if "non_gaussian_caution" not in flags:
                            flags.append("non_gaussian_caution")
                    if step.op == "share" and any(
                        w.code == "zero_universe_sum" for w in warnings
                    ):
                        flags.append("zero_universe_sum")
                    if step.op == "compare" and any(
                        w.code == "alignment_incomplete" for w in warnings
                    ):
                        flags.append("alignment_incomplete")

                    if row_count == 0:
                        status = "empty"
                        if step.on_empty == "warn":
                            warnings.append(
                                WarningItem(
                                    code="empty_result",
                                    message="Query returned 0 rows.",
                                    column=None,
                                )
                            )
                    elif warnings or flags:
                        status = "success_with_warnings"
                    else:
                        status = "success"

                    reliability = ReliabilityInfo(
                        n=row_count,
                        missing_rate=missing_rate,
                        flags=flags,
                    )

                    c_hash = result_content_hash(
                        schema=schema_cols,
                        preview_rows=preview_rows,
                        row_count=row_count,
                        status=status,
                        warnings=[w.model_dump(mode="json") for w in warnings],
                        reliability=reliability.model_dump(mode="json"),
                    )

                    duration_ms = round((time.perf_counter() - step_t0) * 1000.0, 3)
                    result_id = str(uuid.uuid4())
                    provenance = build_provenance(plan, step.step_id, catalog, c_hash)

                    results.append(
                        VerifiedResult(
                            result_id=result_id,
                            plan_id=plan.plan_id,
                            step_id=step.step_id,
                            output_name=out_decl.name,
                            dataset_version_id=plan.dataset_version_id,
                            status=status,  # type: ignore[arg-type]
                            schema=schema_cols,
                            preview_rows=preview_rows,
                            row_count=row_count,
                            data_ref=DataRef(inline=True, artifact_uri=None, preview_max=preview_cap),
                            metrics_digest=None,
                            warnings=warnings,
                            reliability=reliability,
                            stats_notes=stats_notes,
                            execution=ExecutionMeta(
                                engine="duckdb",
                                engine_version=engine_version,
                                duration_ms=duration_ms,
                                rows_scanned=rows_scanned,
                                deterministic_config_hash=det_hash,
                            ),
                            content_hash=c_hash,
                            provenance=provenance,
                        )
                    )

        except SlateAnalyticsError:
            raise
        except duckdb.OutOfMemoryException as exc:
            raise SlateAnalyticsError(
                code=ErrorCode.RESOURCE_LIMIT,
                message=f"DuckDB out of memory: {exc}",
                user_message="This calculation required too much memory. Try filtering the data first.",
            ) from exc
        except duckdb.Error as exc:
            raise SlateAnalyticsError(
                code=ErrorCode.ENGINE_FAILURE,
                message=f"DuckDB execution error: {exc}",
                user_message="The analytical engine encountered an error while running this query.",
            ) from exc

        total_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return ExecutePlanResponse(
            plan_id=plan.plan_id,
            dataset_version_id=plan.dataset_version_id,
            results=results,
            cache_hits={r.output_name: False for r in results},
            total_duration_ms=total_ms,
        )
