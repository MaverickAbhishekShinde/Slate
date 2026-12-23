from __future__ import annotations

from slate_analytics.canonical.plan import plan_cache_key
from slate_analytics.execution.executor import DuckDBExecutor
from slate_analytics.models.errors import ErrorCode, SlateAnalyticsError
from slate_analytics.models.plan import ExecutionPlan
from slate_analytics.models.result import ExecutePlanResponse
from slate_analytics.ops.registry import OpRegistry, build_default_registry
from slate_analytics.ports.cache import NoOpResultCache, ResultCache
from slate_analytics.ports.dataset_resolver import DatasetResolver
from slate_analytics.ports.resource_enforcer import ResourceEnforcer
from slate_analytics.ports.result_store import InMemoryResultStore, ResultStore
from slate_analytics.validation.context import ValidationResult
from slate_analytics.validation.validator import validate_plan as _validate_plan


def validate_plan(
    plan: ExecutionPlan,
    resolver: DatasetResolver,
    registry: OpRegistry | None = None,
    enforcer: ResourceEnforcer | None = None,
) -> ValidationResult:
    """Validate an ExecutionPlan without executing it."""
    return _validate_plan(plan, resolver, registry=registry, enforcer=enforcer)


def execute_plan(
    plan: ExecutionPlan,
    resolver: DatasetResolver,
    result_store: ResultStore | None = None,
    cache: ResultCache | None = None,
    registry: OpRegistry | None = None,
    enforcer: ResourceEnforcer | None = None,
) -> ExecutePlanResponse:
    """Validate, check cache, execute on DuckDB, store results, and return verified outputs."""
    reg = registry or build_default_registry()
    enf = enforcer or ResourceEnforcer()
    store = result_store or InMemoryResultStore()
    c = cache or NoOpResultCache()

    validation = _validate_plan(plan, resolver, registry=reg, enforcer=enf)
    if not validation.valid or validation.catalog is None:
        first_err = validation.errors[0]
        raise SlateAnalyticsError(
            code=first_err.code,
            message=first_err.message,
            user_message=first_err.user_message,
            path=first_err.path,
            fix_hint=first_err.fix_hint,
        )

    cache_key = plan_cache_key(plan, validation.catalog.ingest_checksum)
    cached = c.get(cache_key)
    if cached is not None:
        cached.cache_hits = {r.output_name: True for r in cached.results}
        return cached

    executor = DuckDBExecutor(registry=reg, enforcer=enf)
    response = executor.execute(plan, validation)
    for res in response.results:
        store.save(res)
    c.set(cache_key, response)
    return response
