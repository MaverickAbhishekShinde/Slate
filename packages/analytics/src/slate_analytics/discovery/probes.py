from __future__ import annotations

import uuid
from dataclasses import dataclass

from slate_analytics.models.catalog import DatasetCatalogSnapshot
from slate_analytics.models.plan import (
    DatasetInputRef,
    ExecutionPlan,
    ExecutionStep,
    OutputDecl,
    StepInputRef,
)
from slate_analytics.models.types import is_numeric, is_temporal


@dataclass
class ProbeSpec:
    probe_id: str
    probe_kind: str
    title: str
    plan: ExecutionPlan
    metric_importance: float = 1.0
    target_columns: list[str] | None = None
    outcome_column: str | None = None
    factor_column: str | None = None


def build_discovery_probes(
    catalog: DatasetCatalogSnapshot,
    summable_metrics: list[str] | None = None,
    important_metrics: list[str] | None = None,
    dimensions: list[str] | None = None,
    date_columns: list[str] | None = None,
    outcome_aggregations: dict[str, str] | None = None,
    numeric_factors: list[str] | None = None,
    max_probes: int = 12,
    max_corr_pairs: int = 10,
) -> list[ProbeSpec]:
    """Generate role-driven, domain-agnostic discovery probe plans."""
    probes: list[ProbeSpec] = []
    num_cols = [c.name for c in catalog.columns if is_numeric(c.logical_type)]
    str_cols = [c.name for c in catalog.columns if c.logical_type == "string"]
    temp_cols = (
        date_columns
        if date_columns is not None
        else [c.name for c in catalog.columns if is_temporal(c.logical_type)]
    )

    outcomes = [m for m in (important_metrics or num_cols) if m in num_cols]
    if not outcomes:
        outcomes = num_cols[:3]
    agg_map = dict(outcome_aggregations or {})
    summable = set(summable_metrics) if summable_metrics is not None else {
        m for m in outcomes if agg_map.get(m, "sum") == "sum"
    }
    cat_factors = [d for d in (dimensions or str_cols) if d in str_cols]
    num_factors = [f for f in (numeric_factors or num_cols) if f in num_cols]

    def _agg_fn(col: str) -> str:
        pref = agg_map.get(col)
        if pref == "average":
            return "mean"
        if pref == "sum":
            return "sum"
        return "sum" if col in summable else "mean"

    # 1. Summarize main outcomes over time (only when event_date columns exist)
    for tcol in temp_cols[:1]:
        for out_col in outcomes[:2]:
            if len(probes) >= max_probes:
                break
            fn = _agg_fn(out_col)
            aggs = [
                {"fn": "mean", "column": out_col, "alias": f"avg_{out_col}"},
                {"fn": "count_rows", "alias": "records"},
            ]
            if fn == "sum":
                aggs.insert(0, {"fn": "sum", "column": out_col, "alias": f"sum_{out_col}"})

            plan = ExecutionPlan(
                plan_id=str(uuid.uuid4()),
                dataset_id=catalog.dataset_id,
                dataset_version_id=catalog.dataset_version_id,
                intent=f"Monthly {fn} and average of {out_col} over {tcol}",
                steps=[
                    ExecutionStep(
                        step_id="s1",
                        op="time_bucket",
                        params={"column": tcol, "grain": "month", "output_column": "period"},
                        input=DatasetInputRef(),
                        output_name="bucketed",
                    ),
                    ExecutionStep(
                        step_id="s2",
                        op="aggregate",
                        params={"group_keys": ["period"], "aggregations": aggs},
                        input=StepInputRef(step_id="s1"),
                        depends_on=["s1"],
                        output_name="trend",
                    ),
                    ExecutionStep(
                        step_id="s3",
                        op="sort",
                        params={"keys": [{"column": "period", "direction": "asc"}]},
                        input=StepInputRef(step_id="s2"),
                        depends_on=["s2"],
                        output_name="out",
                    ),
                ],
                outputs=[OutputDecl(name="out", from_step="s3", role="discovery")],
            )
            probes.append(
                ProbeSpec(
                    probe_id=f"probe_trend_{tcol}_{out_col}",
                    probe_kind="period_change",
                    title=f"{out_col} over time ({tcol})",
                    plan=plan,
                    metric_importance=1.25,
                    target_columns=[tcol, out_col],
                    outcome_column=out_col,
                    factor_column=tcol,
                )
            )

    # 2. Test categorical factors against main outcomes (never sum an average-only outcome)
    for factor in cat_factors:
        for out_col in outcomes[:2]:
            if len(probes) >= max_probes:
                continue
            fn = _agg_fn(out_col)
            if fn == "sum":
                aggs = [
                    {"fn": "count_rows", "alias": "row_count"},
                    {"fn": "mean", "column": out_col, "alias": f"avg_{out_col}"},
                    {"fn": "sum", "column": out_col, "alias": f"total_{out_col}"},
                ]
                sort_col = f"avg_{out_col}"
            else:
                aggs = [
                    {"fn": "count_rows", "alias": "row_count"},
                    {"fn": "mean", "column": out_col, "alias": f"avg_{out_col}"},
                ]
                sort_col = f"avg_{out_col}"

            steps = [
                ExecutionStep(
                    step_id="s1",
                    op="aggregate",
                    params={"group_keys": [factor], "aggregations": aggs},
                    input=DatasetInputRef(),
                    output_name="agg",
                ),
            ]
            last_step = "s1"
            if fn == "sum":
                steps.append(
                    ExecutionStep(
                        step_id="s2",
                        op="share",
                        params={"value_column": f"total_{out_col}", "share_column": "share", "as_percent": True},
                        input=StepInputRef(step_id="s1"),
                        depends_on=["s1"],
                        output_name="shared",
                    )
                )
                last_step = "s2"

            sort_id = "s3" if last_step == "s2" else "s2"
            lim_id = "s4" if last_step == "s2" else "s3"
            steps.append(
                ExecutionStep(
                    step_id=sort_id,
                    op="sort",
                    params={"keys": [{"column": sort_col, "direction": "desc"}]},
                    input=StepInputRef(step_id=last_step),
                    depends_on=[last_step],
                    output_name="sorted",
                )
            )
            steps.append(
                ExecutionStep(
                    step_id=lim_id,
                    op="limit",
                    params={"n": 15},
                    input=StepInputRef(step_id=sort_id),
                    depends_on=[sort_id],
                    output_name="out",
                )
            )

            plan = ExecutionPlan(
                plan_id=str(uuid.uuid4()),
                dataset_id=catalog.dataset_id,
                dataset_version_id=catalog.dataset_version_id,
                intent=f"Effect of {factor} on {out_col} (count and average)",
                steps=steps,
                outputs=[OutputDecl(name="out", from_step=lim_id, role="discovery")],
            )
            probes.append(
                ProbeSpec(
                    probe_id=f"probe_factor_{factor}_{out_col}",
                    probe_kind="share_concentration",
                    title=f"{out_col} by {factor}",
                    plan=plan,
                    metric_importance=1.2,
                    target_columns=[factor, out_col],
                    outcome_column=out_col,
                    factor_column=factor,
                )
            )

    # 3. Test numeric factors vs outcomes (correlation screen)
    corr_pairs: list[list[str]] = []
    for out_col in outcomes[:3]:
        for nf in num_factors:
            if nf != out_col and len(corr_pairs) < max_corr_pairs:
                pair = sorted([out_col, nf])
                if pair not in corr_pairs:
                    corr_pairs.append(pair)
    if corr_pairs and len(probes) < max_probes:
        plan = ExecutionPlan(
            plan_id=str(uuid.uuid4()),
            dataset_id=catalog.dataset_id,
            dataset_version_id=catalog.dataset_version_id,
            intent="Correlations between outcomes and numeric factors",
            steps=[
                ExecutionStep(
                    step_id="s1",
                    op="correlation",
                    params={"pairs": corr_pairs, "min_n": 20},
                    input=DatasetInputRef(),
                    output_name="corr",
                )
            ],
            outputs=[OutputDecl(name="corr", from_step="s1", role="discovery")],
        )
        probes.append(
            ProbeSpec(
                probe_id="probe_corr_outcomes",
                probe_kind="correlation",
                title="Relationships with key outcomes",
                plan=plan,
                metric_importance=1.15,
                target_columns=sorted({c for p in corr_pairs for c in p}),
                outcome_column=outcomes[0],
            )
        )

    # 4. Outlier scan on main outcomes (no limit before output so result.row_count is the full count)
    for out_col in outcomes[:2]:
        if len(probes) >= max_probes:
            break
        plan = ExecutionPlan(
            plan_id=str(uuid.uuid4()),
            dataset_id=catalog.dataset_id,
            dataset_version_id=catalog.dataset_version_id,
            intent=f"Detect strong outliers in {out_col}",
            steps=[
                ExecutionStep(
                    step_id="s1",
                    op="anomaly_score",
                    params={"column": out_col, "method": "zscore", "z_threshold": 3.0},
                    input=DatasetInputRef(),
                    output_name="scored",
                ),
                ExecutionStep(
                    step_id="s2",
                    op="filter",
                    params={"predicate": {"op": "eq", "left": "is_anomaly", "right": True}},
                    input=StepInputRef(step_id="s1"),
                    depends_on=["s1"],
                    output_name="out",
                    on_empty="succeed_empty",
                ),
            ],
            outputs=[OutputDecl(name="out", from_step="s2", role="discovery")],
        )
        probes.append(
            ProbeSpec(
                probe_id=f"probe_anomaly_{out_col}",
                probe_kind="anomaly_scan",
                title=f"Outliers in {out_col}",
                plan=plan,
                metric_importance=1.05,
                target_columns=[out_col],
                outcome_column=out_col,
            )
        )

    return probes[:max_probes]


def build_controlled_probe(
    catalog: DatasetCatalogSnapshot,
    outcome_col: str,
    control_factor: str,
    secondary_factor: str,
) -> ProbeSpec:
    """Control for the strongest factor and test whether secondary_factor still changes outcome_col."""
    plan = ExecutionPlan(
        plan_id=str(uuid.uuid4()),
        dataset_id=catalog.dataset_id,
        dataset_version_id=catalog.dataset_version_id,
        intent=f"Test {secondary_factor} effect on {outcome_col} after controlling for {control_factor}",
        steps=[
            ExecutionStep(
                step_id="s1",
                op="aggregate",
                params={
                    "group_keys": [control_factor, secondary_factor],
                    "aggregations": [
                        {"fn": "count_rows", "alias": "row_count"},
                        {"fn": "mean", "column": outcome_col, "alias": f"avg_{outcome_col}"},
                    ],
                },
                input=DatasetInputRef(),
                output_name="stratified",
            ),
            ExecutionStep(
                step_id="s2",
                op="sort",
                params={
                    "keys": [
                        {"column": control_factor, "direction": "asc"},
                        {"column": f"avg_{outcome_col}", "direction": "desc"},
                    ]
                },
                input=StepInputRef(step_id="s1"),
                depends_on=["s1"],
                output_name="sorted",
            ),
            ExecutionStep(
                step_id="s3",
                op="limit",
                params={"n": 30},
                input=StepInputRef(step_id="s2"),
                depends_on=["s2"],
                output_name="out",
            ),
        ],
        outputs=[OutputDecl(name="out", from_step="s3", role="discovery")],
    )
    return ProbeSpec(
        probe_id=f"probe_ctrl_{control_factor}_{secondary_factor}_{outcome_col}",
        probe_kind="controlled_factor",
        title=f"{outcome_col} by {secondary_factor} (controlling for {control_factor})",
        plan=plan,
        metric_importance=1.15,
        target_columns=[control_factor, secondary_factor, outcome_col],
        outcome_column=outcome_col,
        factor_column=secondary_factor,
    )
