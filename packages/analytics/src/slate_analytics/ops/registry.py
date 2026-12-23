from __future__ import annotations

from slate_analytics.ops.definition import OpDefinition


class OpRegistry:
    def __init__(self) -> None:
        self._ops: dict[str, OpDefinition] = {}

    def register(self, op_def: OpDefinition) -> None:
        self._ops[op_def.opcode] = op_def

    def get(self, opcode: str) -> OpDefinition | None:
        return self._ops.get(opcode)

    def all_ops(self) -> dict[str, OpDefinition]:
        return dict(self._ops)

    def implemented_opcodes(self) -> list[str]:
        return sorted(k for k, v in self._ops.items() if v.implemented)

    def stub_opcodes(self) -> list[str]:
        return sorted(k for k, v in self._ops.items() if not v.implemented)

    def export_planner_schema(self) -> list[dict[str, object]]:
        return [
            {
                "opcode": op.opcode,
                "implemented": op.implemented,
                "description": op.description,
            }
            for op in sorted(self._ops.values(), key=lambda o: o.opcode)
        ]


def build_default_registry() -> OpRegistry:
    from slate_analytics.ops.phase1 import register_phase1_ops
    from slate_analytics.ops.phase2 import register_phase2_ops
    from slate_analytics.ops.phase3 import register_phase3_ops
    from slate_analytics.ops.stubs import register_stub_ops

    registry = OpRegistry()
    register_phase1_ops(registry)
    register_phase2_ops(registry)
    register_phase3_ops(registry)
    register_stub_ops(registry)
    return registry
