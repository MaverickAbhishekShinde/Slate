from slate_analytics.ops.phase2.change import CHANGE_OP
from slate_analytics.ops.phase2.compare import COMPARE_OP
from slate_analytics.ops.phase2.rank import RANK_OP
from slate_analytics.ops.phase2.share import SHARE_OP
from slate_analytics.ops.phase2.time_bucket import TIME_BUCKET_OP
from slate_analytics.ops.registry import OpRegistry


def register_phase2_ops(registry: OpRegistry) -> None:
    for op in (TIME_BUCKET_OP, RANK_OP, SHARE_OP, CHANGE_OP, COMPARE_OP):
        registry.register(op)
