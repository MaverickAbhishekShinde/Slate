from __future__ import annotations

import csv
import math
import statistics
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from slate_api.main import app, resolver, store
from slate_analytics import (
    ColumnCatalogEntry,
    DatasetCatalogSnapshot,
    ExecutionPlan,
    ExecutionStep,
    OutputDecl,
    execute_plan,
)
from slate_analytics.models.plan import DatasetInputRef, StepInputRef

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import generate_samples as gs  # noqa: E402


def test_messy_excel_upload_and_multi_sheet_and_discovery(tmp_path: Path) -> None:
    gs.ROOT = tmp_path
    client = TestClient(app)
    xlsx_path = gs.generate_financial_messy_xlsx()
    with xlsx_path.open("rb") as f:
        res = client.post("/api/upload", files={"file": ("financial_messy.xlsx", f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["available_sheets"] == ["Transactions", "Summary Notes"]
    assert data["row_count"] == 120
    change_kinds = {c["kind"] for c in data["changes"]}
    assert "title_rows_skipped" in change_kinds
    assert "blank_rows_skipped" in change_kinds
    assert "numeric_text_cleaned" in change_kinds
    assert "mixed_dates_normalized" in change_kinds

    # Confirm & run automatic discovery (no question asked)
    disc = client.post("/api/discover", json={"session_id": data["session_id"], "dataset_version_id": data["dataset_version_id"]})
    assert disc.status_code == 200, disc.text
    dd = disc.json()
    assert len(dd["cards"]) >= 1
    # Verify persistence via session reload
    ws = client.get(f"/api/sessions/{data['session_id']}")
    assert ws.status_code == 200
    assert len(ws.json()["cards"]) == len(dd["cards"])
    assert len(ws.json()["timeline"]) >= 2


def test_hr_pii_masking_and_discovery(tmp_path: Path) -> None:
    gs.ROOT = tmp_path
    client = TestClient(app)
    hr_path = gs.generate_hr_csv()
    with hr_path.open("rb") as f:
        res = client.post("/api/upload", files={"file": ("hr_people.csv", f, "text/csv")})
    assert res.status_code == 200, res.text
    data = res.json()
    pii_cols = set(data["profile"]["pii_columns"])
    assert "email" in pii_cols
    assert "phone" in pii_cols

    # Verify masked_samples contain [REDACTED]
    for col in data["profile"]["columns"]:
        if col["name"] in ("email", "phone"):
            assert all(v == "[REDACTED]" for v in col["masked_samples"])

    disc = client.post("/api/discover", json={"session_id": data["session_id"], "dataset_version_id": data["dataset_version_id"]})
    assert disc.status_code == 200
    assert len(disc.json()["cards"]) >= 1


def test_sports_upload_and_15_independent_python_checks(tmp_path: Path) -> None:
    gs.ROOT = tmp_path
    client = TestClient(app)
    sp_path = gs.generate_sports_csv()
    with sp_path.open("rb") as f:
        res = client.post("/api/upload", files={"file": ("sports_matches.csv", f, "text/csv")})
    assert res.status_code == 200
    data = res.json()
    ver = store.get_version(data["dataset_version_id"])
    assert ver is not None
    snap = DatasetCatalogSnapshot(
        dataset_id=ver["dataset_id"],
        dataset_version_id=ver["dataset_version_id"],
        parquet_uri=ver["parquet_uri"],
        ingest_checksum=ver["ingest_checksum"],
        columns=[ColumnCatalogEntry(name=c["name"], logical_type=c["logical_type"]) for c in ver["columns"]],
    )
    resolver.register(snap)

    # Load raw CSV independently in plain Python
    with sp_path.open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    pts = [int(r["points_scored"]) for r in rows]
    assists = [int(r["assists"]) for r in rows]
    turnovers = [int(r["turnovers"]) for r in rows]
    poss = [float(r["possession_pct"]) for r in rows]

    def run_single(plan_id: str, steps: list[ExecutionStep], out_step: str) -> list[dict]:
        p = ExecutionPlan(
            plan_id=plan_id,
            dataset_id=snap.dataset_id,
            dataset_version_id=snap.dataset_version_id,
            steps=steps,
            outputs=[OutputDecl(name="out", from_step=out_step)],
        )
        return execute_plan(p, resolver).results[0].preview_rows

    def agg(pid: str, fn: str, col: str | None, alias: str) -> float:
        r = run_single(
            pid,
            [
                ExecutionStep(
                    step_id="s1",
                    op="aggregate",
                    params={"aggregations": [{"fn": fn, "column": col, "alias": alias}]},
                    input=DatasetInputRef(),
                    output_name="out",
                )
            ],
            "s1",
        )
        return float(r[0][alias])

    # 15 independent checks against plain Python
    assert agg("q1", "count_rows", None, "n") == len(rows)
    assert agg("q2", "sum", "points_scored", "s") == sum(pts)
    assert math.isclose(agg("q3", "mean", "points_scored", "m"), statistics.mean(pts), rel_tol=1e-6)
    assert math.isclose(agg("q4", "median", "points_scored", "med"), statistics.median(pts), rel_tol=1e-6)
    assert agg("q5", "min", "points_scored", "mn") == min(pts)
    assert agg("q6", "max", "points_scored", "mx") == max(pts)
    assert math.isclose(agg("q7", "std", "points_scored", "sd"), statistics.stdev(pts), rel_tol=1e-6)
    assert math.isclose(agg("q8", "var", "points_scored", "vr"), statistics.variance(pts), rel_tol=1e-6)
    assert agg("q9", "sum", "assists", "sa") == sum(assists)
    assert math.isclose(agg("q10", "mean", "turnovers", "mt"), statistics.mean(turnovers), rel_tol=1e-6)
    assert agg("q11", "count_distinct", "team", "nt") == len({r["team"] for r in rows})

    # Q12: Home vs Away mean points
    home_mean = statistics.mean(int(r["points_scored"]) for r in rows if r["venue"] == "Home")
    away_mean = statistics.mean(int(r["points_scored"]) for r in rows if r["venue"] == "Away")
    cmp_r = run_single(
        "q12",
        [
            ExecutionStep(
                step_id="s1",
                op="compare",
                params={
                    "left": {"column": "venue", "equals": "Home"},
                    "right": {"column": "venue", "equals": "Away"},
                    "align_keys": [],
                    "metrics": [{"column": "points_scored", "fn": "mean", "alias": "pts"}],
                    "change_mode": "absolute",
                },
                input=DatasetInputRef(),
                output_name="out",
            )
        ],
        "s1",
    )
    assert math.isclose(cmp_r[0]["pts_left"], home_mean, rel_tol=1e-6)
    assert math.isclose(cmp_r[0]["pts_right"], away_mean, rel_tol=1e-6)

    # Q13: Highest-scoring team total points
    by_team: dict[str, int] = {}
    for r in rows:
        by_team[r["team"]] = by_team.get(r["team"], 0) + int(r["points_scored"])
    top_team_py = max(by_team.items(), key=lambda kv: kv[1])
    top_r = run_single(
        "q13",
        [
            ExecutionStep(
                step_id="s1",
                op="aggregate",
                params={
                    "group_keys": ["team"],
                    "aggregations": [{"fn": "sum", "column": "points_scored", "alias": "tot"}],
                },
                input=DatasetInputRef(),
                output_name="a",
            ),
            ExecutionStep(
                step_id="s2",
                op="sort",
                params={"keys": [{"column": "tot", "direction": "desc"}]},
                input=StepInputRef(step_id="s1"),
                depends_on=["s1"],
                output_name="s",
            ),
            ExecutionStep(
                step_id="s3",
                op="limit",
                params={"n": 1},
                input=StepInputRef(step_id="s2"),
                depends_on=["s2"],
                output_name="out",
            ),
        ],
        "s3",
    )
    assert top_r[0]["team"] == top_team_py[0]
    assert top_r[0]["tot"] == top_team_py[1]

    # Q14: Pearson correlation points vs possession
    mx, my = statistics.mean(pts), statistics.mean(poss)
    num = sum((a - mx) * (b - my) for a, b in zip(pts, poss))
    den = math.sqrt(sum((a - mx) ** 2 for a in pts) * sum((b - my) ** 2 for b in poss))
    py_corr = num / den
    corr_r = run_single(
        "q14",
        [
            ExecutionStep(
                step_id="s1",
                op="correlation",
                params={"columns": ["points_scored", "possession_pct"], "min_n": 30},
                input=DatasetInputRef(),
                output_name="out",
            )
        ],
        "s1",
    )
    assert math.isclose(corr_r[0]["coefficient"], py_corr, rel_tol=1e-6)

    # Q15: Matches with points >= 90
    ge90_py = sum(1 for x in pts if x >= 90)
    ge90_r = run_single(
        "q15",
        [
            ExecutionStep(
                step_id="s1",
                op="filter",
                params={"predicate": {"op": "gte", "left": "points_scored", "right": 90}},
                input=DatasetInputRef(),
                output_name="f",
            ),
            ExecutionStep(
                step_id="s2",
                op="aggregate",
                params={"aggregations": [{"fn": "count_rows", "alias": "n"}]},
                input=StepInputRef(step_id="s1"),
                depends_on=["s1"],
                output_name="out",
            ),
        ],
        "s2",
    )
    assert ge90_r[0]["n"] == ge90_py
