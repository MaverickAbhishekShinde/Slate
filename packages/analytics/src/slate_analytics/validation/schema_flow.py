from __future__ import annotations

from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import DatasetInputRef, ExecutionStep, StepInputRef
from slate_analytics.models.types import RelationSchema
from slate_analytics.ops.registry import OpRegistry


def simulate_schema_flow(
    ordered_steps: list[ExecutionStep],
    root_schema: RelationSchema,
    registry: OpRegistry,
) -> tuple[dict[str, RelationSchema], dict[str, RelationSchema], list[ValidationError]]:
    errors: list[ValidationError] = []
    step_input_schemas: dict[str, RelationSchema] = {}
    step_output_schemas: dict[str, RelationSchema] = {}

    for idx, step in enumerate(ordered_steps):
        path = f"steps[{idx}]"
        if isinstance(step.input, DatasetInputRef):
            in_schema = root_schema
        elif isinstance(step.input, StepInputRef):
            in_schema = step_output_schemas.get(step.input.step_id)  # type: ignore[assignment]
            if in_schema is None:
                errors.append(
                    ValidationError(
                        code=ErrorCode.PLAN_INVALID,
                        message=f"Input schema unavailable for step '{step.input.step_id}'",
                        user_message="A previous step failed validation.",
                        path=f"{path}.input",
                    )
                )
                continue
        else:
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Unsupported input reference type in step '{step.step_id}'",
                    user_message="Invalid step input reference.",
                    path=f"{path}.input",
                )
            )
            continue

        step_input_schemas[step.step_id] = in_schema

        op_def = registry.get(step.op)
        if op_def is None:
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Unknown operation '{step.op}'",
                    user_message=f"Operation '{step.op}' is not supported.",
                    path=f"{path}.op",
                    fix_hint=f"Implemented operations: {', '.join(registry.implemented_opcodes())}",
                )
            )
            continue

        if not op_def.implemented:
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Operation '{step.op}' is registered as a stub and not yet implemented",
                    user_message=f"Operation '{step.op}' is not available in this engine version.",
                    path=f"{path}.op",
                    fix_hint=f"Use one of: {', '.join(registry.implemented_opcodes())}",
                )
            )
            continue

        param_errors = op_def.validate_params(step.params, in_schema, f"{path}.params")
        if param_errors:
            errors.extend(param_errors)
            continue

        out_schema = op_def.output_schema(step.params, in_schema)
        step_output_schemas[step.step_id] = out_schema

    return step_input_schemas, step_output_schemas, errors
