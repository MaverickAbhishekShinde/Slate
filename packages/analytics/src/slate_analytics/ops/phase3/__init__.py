from slate_analytics.ops.phase3.anomaly_score import ANOMALY_SCORE_OP
from slate_analytics.ops.phase3.correlation import CORRELATION_OP
from slate_analytics.ops.phase3.describe import DESCRIBE_OP
from slate_analytics.ops.phase3.distribution import DISTRIBUTION_OP
from slate_analytics.ops.phase3.percentile import PERCENTILE_OP
from slate_analytics.ops.registry import OpRegistry


def register_phase3_ops(registry: OpRegistry) -> None:
    for op in (DISTRIBUTION_OP, PERCENTILE_OP, CORRELATION_OP, ANOMALY_SCORE_OP, DESCRIBE_OP):
        registry.register(op)
