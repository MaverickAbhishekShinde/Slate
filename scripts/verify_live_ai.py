from __future__ import annotations

import csv
import json
import math
import statistics
from pathlib import Path
from typing import Any

import httpx

API = "http://127.0.0.1:8000"
SAMPLES = Path(__file__).resolve().parents[1] / "data" / "samples"
OUT_JSON = Path(__file__).resolve().parents[1] / "data" / "live_verification_results.json"


def upload_and_discover(client: httpx.Client, path: Path) -> dict[str, Any]:
    with path.open("rb") as f:
        up = client.post("/api/upload", files={"file": (path.name, f)}, timeout=60.0)
    up.raise_for_status()
    up_data = up.json()

    conf = client.post(
        f"/api/datasets/versions/{up_data['dataset_version_id']}/confirm",
        json={"sheet_name": up_data.get("sheet_name"), "type_overrides": {}},
        timeout=60.0,
    )
    conf.raise_for_status()
    ver_id = conf.json()["dataset_version_id"]

    disc = client.post(
        "/api/discover",
        json={"session_id": up_data["session_id"], "dataset_version_id": ver_id},
        timeout=120.0,
    )
    disc.raise_for_status()
    dd = disc.json()
    return {
        "filename": path.name,
        "session_id": up_data["session_id"],
        "dataset_version_id": ver_id,
        "changes": up_data["changes"],
        "knowledge": dd["knowledge"],
        "overall_summary": dd["overall_summary"],
        "cards": dd["cards"],
    }


def _extract_numeric(rows: list[dict[str, Any]]) -> float | None:
    if not rows:
        return None
    row = rows[0]
    for v in row.values():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return None


def main() -> None:
    client = httpx.Client(base_url=API, timeout=120.0)
    health = client.get("/api/health").json()
    print("Health:", json.dumps(health))
    if not health.get("ai_configured"):
        raise SystemExit("ERROR: ai_configured is false! Check .env and restart API.")

    # Part 1: Upload financial, HR, sports with no question
    discoveries: list[dict[str, Any]] = []
    for fname in ("financial_messy.xlsx", "hr_people.csv", "sports_matches.csv"):
        print(f"\n=== Uploading & Discovering: {fname} ===")
        res = upload_and_discover(client, SAMPLES / fname)
        discoveries.append(res)
        k = res["knowledge"]
        print(f"Subject area: {k.get('subject_area')} | AI generated: {k.get('ai_generated')} | Row grain: {k.get('row_grain')}")
        print("Column meanings:")
        for c in k.get("columns", []):
            print(f"  - {c['name']} ({c['role']}, summable={c['summable']}): {c['meaning']}")
        print(f"Findings ({len(res['cards'])} cards):")
        for card in res["cards"]:
            print(f"  * {card['title']}: {card['key_finding']}")

    # Part 2: 15 real questions through /api/ask on sports_matches.csv
    sports_disc = discoveries[2]
    sports_ver_id = sports_disc["dataset_version_id"]
    sports_sess_id = sports_disc["session_id"]

    with (SAMPLES / "sports_matches.csv").open("r", encoding="utf-8") as f:
        raw_rows = list(csv.DictReader(f))

    pts = [int(r["points_scored"]) for r in raw_rows]
    assists = [int(r["assists"]) for r in raw_rows]
    turnovers = [int(r["turnovers"]) for r in raw_rows]
    poss = [float(r["possession_pct"]) for r in raw_rows]

    by_team_pts: dict[str, int] = {}
    by_team_cnt: dict[str, int] = {}
    for r in raw_rows:
        t = r["team"]
        by_team_pts[t] = by_team_pts.get(t, 0) + int(r["points_scored"])
        by_team_cnt[t] = by_team_cnt.get(t, 0) + 1
    top_team = max(by_team_pts.items(), key=lambda kv: kv[1])
    bot_team = min(by_team_pts.items(), key=lambda kv: kv[1])

    home_pts = [int(r["points_scored"]) for r in raw_rows if r["venue"] == "Home"]
    away_pts = [int(r["points_scored"]) for r in raw_rows if r["venue"] == "Away"]

    mx, my = statistics.mean(pts), statistics.mean(poss)
    corr_pts_poss = sum((a - mx) * (b - my) for a, b in zip(pts, poss)) / math.sqrt(
        sum((a - mx) ** 2 for a in pts) * sum((b - my) ** 2 for b in poss)
    )
    wins = sum(1 for r in raw_rows if r["win"] == "yes")
    ge90 = sum(1 for x in pts if x >= 90)

    questions: list[tuple[str, Any, Any]] = [
        ("How many matches are in the dataset?", len(raw_rows), lambda rows: _extract_numeric(rows)),
        ("What is the total points_scored across all matches?", sum(pts), lambda rows: _extract_numeric(rows)),
        ("What is the average points_scored per match?", round(statistics.mean(pts), 4), lambda rows: _extract_numeric(rows)),
        ("What is the median points_scored?", round(statistics.median(pts), 4), lambda rows: _extract_numeric(rows)),
        ("What is the minimum points_scored?", min(pts), lambda rows: _extract_numeric(rows)),
        ("What is the maximum points_scored?", max(pts), lambda rows: _extract_numeric(rows)),
        ("What is the total assists across all matches?", sum(assists), lambda rows: _extract_numeric(rows)),
        ("What is the average turnovers per match?", round(statistics.mean(turnovers), 4), lambda rows: _extract_numeric(rows)),
        ("How many distinct teams are there?", len(by_team_pts), lambda rows: _extract_numeric(rows)),
        ("Which team has the highest total points_scored and what is their total?", {"team": top_team[0], "total": top_team[1]}, lambda rows: rows[0] if rows else None),
        ("Which team has the lowest total points_scored?", bot_team[0], lambda rows: rows[0].get("team") if rows else None),
        ("What is the average points_scored for Home matches vs Away matches?", {"Home": round(statistics.mean(home_pts), 4), "Away": round(statistics.mean(away_pts), 4)}, lambda rows: rows),
        ("What is the Pearson correlation between points_scored and possession_pct?", round(corr_pts_poss, 4), lambda rows: rows[0].get("coefficient") if rows else None),
        ("How many matches had points_scored >= 90?", ge90, lambda rows: _extract_numeric(rows)),
        ("How many matches were won (win = true)?", wins, lambda rows: _extract_numeric(rows)),
    ]

    qa_results: list[dict[str, Any]] = []
    passed = 0
    print("\n=== Running 15 Questions via /api/ask ===")
    import time
    for idx, (q, expected, extractor) in enumerate(questions, 1):
        if idx > 1:
            time.sleep(8)
        resp = client.post(
            "/api/ask",
            json={
                "session_id": sports_sess_id,
                "dataset_version_id": sports_ver_id,
                "question": q,
            },
            timeout=120.0,
        )
        data = resp.json()
        status = data.get("status")
        if status != "ok":
            print(f"Q{idx}: FAIL ({status}) - {data.get('reason')}")
            qa_results.append(
                {
                    "idx": idx,
                    "question": q,
                    "status": status,
                    "plan_steps": [],
                    "result": data.get("reason"),
                    "expected": expected,
                    "pass": False,
                }
            )
            continue

        card = data["card"]
        rows = card["table"]["rows"]
        steps = card["working"]["steps"]
        extracted = extractor(rows)

        ok = False
        if isinstance(expected, (int, float)) and isinstance(extracted, (int, float)):
            ok = math.isclose(float(extracted), float(expected), rel_tol=1e-3, abs_tol=1e-2)
        elif isinstance(expected, str):
            ok = str(extracted) == expected or expected in json.dumps(rows)
        elif idx == 10 and isinstance(rows, list) and rows:
            vals = list(rows[0].values())
            ok = (top_team[0] in vals) and any(
                isinstance(v, (int, float)) and math.isclose(float(v), float(top_team[1]), rel_tol=1e-3)
                for v in vals
            )
        elif idx == 12 and isinstance(rows, list) and rows:
            flat = json.dumps(rows)
            h_exp = round(statistics.mean(home_pts), 2)
            a_exp = round(statistics.mean(away_pts), 2)
            nums = [
                float(v)
                for r in rows
                for v in r.values()
                if isinstance(v, (int, float)) and not isinstance(v, bool)
            ]
            ok = any(math.isclose(n, h_exp, abs_tol=0.05) for n in nums) and any(
                math.isclose(n, a_exp, abs_tol=0.05) for n in nums
            )

        if ok:
            passed += 1
        print(f"Q{idx}: {'PASS' if ok else 'FAIL'} | Q: {q} | Got: {rows[:2]} | Expected: {expected}")
        qa_results.append(
            {
                "idx": idx,
                "question": q,
                "status": status,
                "attempts": data.get("plan_attempts"),
                "plan_steps": steps,
                "result_rows": rows[:5],
                "extracted": extracted,
                "expected": expected,
                "pass": ok,
            }
        )

    print(f"\nSUMMARY: {passed}/15 passed")
    OUT_JSON.write_text(
        json.dumps({"discoveries": discoveries, "qa_15": qa_results, "passed": passed}, indent=2, default=str),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
