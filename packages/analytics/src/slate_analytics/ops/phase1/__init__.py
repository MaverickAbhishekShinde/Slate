from slate_analytics.ops.phase1.aggregate import AGGREGATE_OP
from slate_analytics.ops.phase1.derive import DERIVE_OP
from slate_analytics.ops.phase1.filter import FILTER_OP
from slate_analytics.ops.phase1.limit import LIMIT_OP
from slate_analytics.ops.phase1.select import SELECT_OP
from slate_analytics.ops.phase1.sort import SORT_OP
from slate_analytics.ops.registry import OpRegistry


def register_phase1_ops(registry: OpRegistry) -> None:
    for op in (SELECT_OP, FILTER_OP, DERIVE_OP, AGGREGATE_OP, SORT_OP, LIMIT_OP):
        registry.register(op)
