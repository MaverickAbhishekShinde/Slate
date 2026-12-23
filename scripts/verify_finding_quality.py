from __future__ import annotations

import csv
import json
import random
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx

API = "http://127.0.0.1:8000"
SAMPLES = Path(__file__).resolve().parents[1] / "data" / "samples"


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
        json={"session_id": up_data["session_id"], "dataset_version_id": ver_id, "force_refresh": True},
        timeout=120.0,
    )
    disc.raise_for_status()
    dd = disc.json()
    return {
        "filename": path.name,
        "session_id": up_data["session_id"],
        "dataset_version_id": ver_id,
        "overall_summary": dd["overall_summary"],
        "cards": dd["cards"],
        "knowledge": dd["knowledge"],
    }


def make_planted_csv(path: Path) -> None:
    rng = random.Random(77)
    base = date(2025, 1, 1)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["event_date", "segment", "metric_a", "metric_b"])
        for i in range(180):
            d = base + timedelta(days=(i % 6) * 30 + (i // 6))
            seg = ["Alpha", "Beta", "Gamma"][i % 3]
            # Planted time jump in months 4-6 AND planted 3x segment disparity
            month_mult = 2.2 if (i % 6) >= 3 else 1.0
            seg_mult = 3.0 if seg == "Alpha" else 1.0
            a = round(rng.uniform(20, 40) * seg_mult * month_mult, 2)
            b = round(2.5 * a + rng.gauss(0, 3.0), 2)  # r > 0.95
            if i in (10, 85):  # 2 strong 6-sigma outliers
                a = 850.0
            w.writerow([d.isoformat(), seg, a, b])


def make_random_csv(path: Path) -> None:
    rng = random.Random(999)
    base = date(2025, 1, 1)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["recorded_date", "group_name", "val_x", "val_y"])
        groups = ["GroupA", "GroupB", "GroupC", "GroupD"]
        for i in range(160):
            d = base + timedelta(days=(i % 8) * 30 + (i // 8))
            g = groups[i % 4]
            x = round(rng.uniform(95, 105), 2)
            y = round(rng.uniform(45, 55), 2)
            w.writerow([d.isoformat(), g, x, y])


def main() -> None:
    client = httpx.Client(base_url=API, timeout=120.0)
    health = client.get("/api/health").json()
    print("Health:", json.dumps(health))

    with tempfile.TemporaryDirectory() as tmp:
        planted_path = Path(tmp) / "planted_patterns.csv"
        random_path = Path(tmp) / "random_noise.csv"
        make_planted_csv(planted_path)
        make_random_csv(random_path)

        print("\n=== 1. Planted Patterns Test ===")
        planted = upload_and_discover(client, planted_path)
        print(f"Cards produced: {len(planted['cards'])}")
        for c in planted["cards"]:
            print(f"  * [{c.get('score')}] {c['title']}: {c['key_finding']}")
            print(f"    Why it matters: {c['narrative']}")
        assert len(planted["cards"]) >= 2, "Expected at least 2 strong planted findings!"

        time.sleep(8)
        print("\n=== 2. Random Noise Test (Expect 0 cards) ===")
        rnd = upload_and_discover(client, random_path)
        print(f"Cards produced: {len(rnd['cards'])} | Summary: {rnd['overall_summary']}")
        assert len(rnd["cards"]) == 0, f"Expected 0 cards on random noise, got {len(rnd['cards'])}"

    # 3. Three Samples (After)
    print("\n=== 3. Three Samples (After) ===")
    sports_info: dict[str, Any] = {}
    for fname in ("financial_messy.xlsx", "hr_people.csv", "sports_matches.csv"):
        time.sleep(10)
        res = upload_and_discover(client, SAMPLES / fname)
        if fname == "sports_matches.csv":
            sports_info = res
        print(f"\n--- {fname}: {len(res['cards'])} cards ---")
        print(f"Summary: {res['overall_summary']}")
        for c in res["cards"]:
            print(f"  * [{c.get('score')}] {c['title']}: {c['key_finding']}")
            print(f"    Narrative: {c['narrative']}")

    # 4. Context-dependent follow-ups on sports_matches.csv
    print("\n=== 4. Context-Dependent Follow-ups ===")
    sid = sports_info["session_id"]
    vid = sports_info["dataset_version_id"]
    followups = [
        "Which team has the highest total points_scored?",
        "why?",
        "break that down by month",
        "exclude that team",
    ]
    for q in followups:
        time.sleep(10)
        r = client.post(
            "/api/ask",
            json={"session_id": sid, "dataset_version_id": vid, "question": q},
            timeout=120.0,
        ).json()
        print(f"\nQ: {q} -> status={r.get('status')}")
        if r.get("status") == "ok":
            card = r["card"]
            print(f"  Title: {card['title']}")
            print(f"  Key finding: {card['key_finding']}")
            print(f"  Rows: {card['table']['rows'][:3]}")
        else:
            print(f"  Reason: {r.get('reason')} | Suggestion: {r.get('suggested_question')}")


if __name__ == "__main__":
    main()
