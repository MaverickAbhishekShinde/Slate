from __future__ import annotations

from slate_analytics.models.config import DeterministicConfig, ResourceLimits
from slate_analytics.models.plan import DatasetInputRef, ExecutionStep, StepInputRef
from slate_analytics.models.types import RelationSchema
from slate_analytics.ops.definition import CompileContext, CompiledStep
from slate_analytics.ops.registry import OpRegistry


def compile_step(
    step: ExecutionStep,
    registry: OpRegistry,
    input_schema: RelationSchema,
    step_view_map: dict[str, str],
    deterministic_config: DeterministicConfig,
    resource_limits: ResourceLimits,
) -> CompiledStep:
    op_def = registry.get(step.op)
    if op_def is None or not op_def.implemented or op_def.compile is None:
        raise ValueError(f"Cannot compile unimplemented op '{step.op}'")

    if isinstance(step.input, DatasetInputRef):
        input_view = "dataset"
    elif isinstance(step.input, StepInputRef):
        input_view = step_view_map[step.input.step_id]
    else:
        raise ValueError(f"Unknown input ref type in step '{step.step_id}'")

    ctx = CompileContext(
        deterministic_config=deterministic_config,
        resource_limits=resource_limits,
        input_schema=input_schema,
        input_view=input_view,
        step_id=step.step_id,
        output_name=step.output_name,
    )
    return op_def.compile(step, input_view, ctx)
