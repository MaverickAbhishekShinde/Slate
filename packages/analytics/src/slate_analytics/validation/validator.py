from __future__ import annotations

from slate_analytics.models.errors import ErrorCode, SlateAnalyticsError, ValidationError
from slate_analytics.models.plan import ExecutionPlan
from slate_analytics.ops.registry import OpRegistry, build_default_registry
from slate_analytics.ports.dataset_resolver import DatasetResolver
from slate_analytics.ports.resource_enforcer import ResourceEnforcer
from slate_analytics.validation.context import ValidationContext, ValidationResult
from slate_analytics.validation.dag import check_dag
from slate_analytics.validation.schema_flow import simulate_schema_flow
from slate_analytics.version import PLAN_SCHEMA_VERSION


def _stage_schema(ctx: ValidationContext) -> None:
    if ctx.plan.plan_schema_version != PLAN_SCHEMA_VERSION:
        ctx.errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message=f"Unsupported plan_schema_version '{ctx.plan.plan_schema_version}'",
                user_message="Unsupported analytical plan format.",
                path="plan_schema_version",
                fix_hint=f"Use '{PLAN_SCHEMA_VERSION}'.",
            )
        )


def _stage_identity_and_artifact(ctx: ValidationContext, resolver: DatasetResolver) -> None:
    try:
        catalog = resolver.resolve(ctx.plan.dataset_id, ctx.plan.dataset_version_id)
        resolver.assert_in_sandbox(catalog.parquet_uri)
        ctx.catalog = catalog
    except SlateAnalyticsError as exc:
        ctx.errors.append(exc.to_validation_error())


def _stage_dag(ctx: ValidationContext) -> None:
    ordered, dag_errors = check_dag(ctx.plan.steps)
    ctx.errors.extend(dag_errors)
    if dag_errors:
        return
    ctx.ordered_steps = ordered
    step_ids = {s.step_id for s in ordered}
    for idx, out in enumerate(ctx.plan.outputs):
        if out.from_step not in step_ids:
            ctx.errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Output '{out.name}' references unknown step '{out.from_step}'",
                    user_message="Plan output references a missing step.",
                    path=f"outputs[{idx}].from_step",
                    fix_hint=f"Valid step_ids: {', '.join(sorted(step_ids))}",
                )
            )


def _stage_limits(ctx: ValidationContext, enforcer: ResourceEnforcer) -> None:
    ctx.errors.extend(enforcer.check_limits(ctx.plan.resource_limits))


def _stage_safety(ctx: ValidationContext, registry: OpRegistry) -> None:
    for idx, step in enumerate(ctx.plan.steps):
        if registry.get(step.op) is None:
            ctx.errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Unregistered opcode '{step.op}'",
                    user_message=f"Operation '{step.op}' is not allowed.",
                    path=f"steps[{idx}].op",
                )
            )
        # Ensure output_name is a safe identifier (no SQL injection risk even when quoted)
        if "\x00" in step.output_name:
            ctx.errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message="Null byte in output_name",
                    user_message="Invalid step output name.",
                    path=f"steps[{idx}].output_name",
                )
            )


def _stage_catalog_and_types(ctx: ValidationContext, registry: OpRegistry) -> None:
    if ctx.catalog is None or not ctx.ordered_steps:
        return
    root_schema = ctx.catalog.to_relation_schema()
    in_schemas, out_schemas, flow_errors = simulate_schema_flow(
        ctx.ordered_steps, root_schema, registry
    )
    ctx.step_input_schemas = in_schemas
    ctx.step_schemas = out_schemas
    ctx.errors.extend(flow_errors)


def validate_plan(
    plan: ExecutionPlan,
    resolver: DatasetResolver,
    registry: OpRegistry | None = None,
    enforcer: ResourceEnforcer | None = None,
) -> ValidationResult:
    """Run the ordered validation pipeline from spec §10.1."""
    reg = registry or build_default_registry()
    enf = enforcer or ResourceEnforcer()
    ctx = ValidationContext(plan=plan)

    _stage_schema(ctx)
    _stage_identity_and_artifact(ctx, resolver)
    _stage_dag(ctx)
    _stage_limits(ctx, enf)
    _stage_safety(ctx, reg)
    if not ctx.errors:
        _stage_catalog_and_types(ctx, reg)

    return ValidationResult(
        valid=len(ctx.errors) == 0,
        errors=ctx.errors,
        ordered_steps=ctx.ordered_steps,
        step_schemas=ctx.step_schemas,
        step_input_schemas=ctx.step_input_schemas,
        catalog=ctx.catalog,
    )
