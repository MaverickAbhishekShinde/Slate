from __future__ import annotations

from collections import defaultdict, deque

from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep, StepInputRef


def check_dag(steps: list[ExecutionStep]) -> tuple[list[ExecutionStep], list[ValidationError]]:
    errors: list[ValidationError] = []
    step_map: dict[str, ExecutionStep] = {}
    for idx, step in enumerate(steps):
        if step.step_id in step_map:
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Duplicate step_id '{step.step_id}'",
                    user_message="Execution plan contains duplicate step identifiers.",
                    path=f"steps[{idx}].step_id",
                )
            )
        step_map[step.step_id] = step

    if errors:
        return [], errors

    adjacency: dict[str, list[str]] = defaultdict(list)
    indegree: dict[str, int] = {s.step_id: 0 for s in steps}

    for idx, step in enumerate(steps):
        deps = set(step.depends_on)
        if isinstance(step.input, StepInputRef):
            deps.add(step.input.step_id)
        for dep in sorted(deps):
            if dep not in step_map:
                errors.append(
                    ValidationError(
                        code=ErrorCode.PLAN_INVALID,
                        message=f"Step '{step.step_id}' references unknown dependency '{dep}'",
                        user_message="Execution plan references a missing step.",
                        path=f"steps[{idx}].depends_on",
                        fix_hint=f"Valid step_ids: {', '.join(sorted(step_map))}",
                    )
                )
            elif dep == step.step_id:
                errors.append(
                    ValidationError(
                        code=ErrorCode.PLAN_INVALID,
                        message=f"Step '{step.step_id}' depends on itself",
                        user_message="Execution plan contains a self-referencing step.",
                        path=f"steps[{idx}].depends_on",
                    )
                )
            else:
                adjacency[dep].append(step.step_id)
                indegree[step.step_id] += 1

    if errors:
        return [], errors

    # Deterministic Kahn's algorithm with sorted tie-break on step_id
    ready = deque(sorted(sid for sid, deg in indegree.items() if deg == 0))
    ordered: list[ExecutionStep] = []
    while ready:
        sid = ready.popleft()
        ordered.append(step_map[sid])
        for nxt in sorted(adjacency[sid]):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                ready.append(nxt)
                ready = deque(sorted(ready))

    if len(ordered) != len(steps):
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="Execution plan contains a cycle in step dependencies",
                user_message="Execution plan contains circular dependencies and cannot run.",
                path="steps",
                fix_hint="Remove cyclic depends_on/input references between steps.",
            )
        )
        return [], errors

    return ordered, errors


def topo_sort_steps(steps: list[ExecutionStep]) -> list[ExecutionStep]:
    ordered, errors = check_dag(steps)
    if errors:
        raise ValueError(errors[0].message)
    return ordered
