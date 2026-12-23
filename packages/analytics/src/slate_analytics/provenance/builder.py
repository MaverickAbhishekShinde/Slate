from __future__ import annotations

from slate_analytics.models.catalog import DatasetCatalogSnapshot
from slate_analytics.models.plan import ExecutionPlan
from slate_analytics.models.result import ProvenanceInfo


def build_provenance(
    plan: ExecutionPlan,
    step_id: str,
    catalog: DatasetCatalogSnapshot,
    content_hash: str,
) -> ProvenanceInfo:
    return ProvenanceInfo(
        plan_id=plan.plan_id,
        step_id=step_id,
        dataset_id=plan.dataset_id,
        dataset_version_id=plan.dataset_version_id,
        ingest_checksum=catalog.ingest_checksum,
        content_hash=content_hash,
        planner_prompt_version=plan.provenance.planner_prompt_version,
        planner_model=plan.provenance.planner_model,
        knowledge_version_id=plan.provenance.knowledge_version_id,
    )
