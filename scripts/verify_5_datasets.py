from __future__ import annotations

import csv
import random
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

import httpx

API = "http://127.0.0.1:8001"
SAMPLES = Path(__file__).resolve().parents[1] / "data" / "samples"


def create_clinic_csv(path: Path) -> None:
    rng = random.Random(505)
    wings = ["East_Wing", "West_Wing", "North_Wing"]
    triage = ["Urgent", "Standard", "Low_Priority"]
    base = date(2025, 1, 1)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["visit_id", "visit_date", "patient_birth_date", "clinic_wing", "triage_level", "wait_minutes", "consultation_minutes", "staff_on_duty"])
        for i in range(1, 181):
            vd = base + timedelta(days=i)
            bd = date(1950 + (i % 50), 1 + (i % 12), 1 + (i % 28))
            wing = rng.choice(wings)
            tr = rng.choice(triage)
            # Strongest factor: triage_level; secondary factor: West_Wing still slower even within same triage_level!
            base_wait = 12.0 if tr == "Urgent" else (32.0 if tr == "Standard" else 62.0)
            wing_add = 22.0 if wing == "West_Wing" else 0.0
            wait = round(max(3.0, base_wait + wing_add + rng.gauss(0, 5.0)), 1)
            consult = round(max(5.0, rng.gauss(18.0, 4.0)), 1)
            staff = rng.randint(4, 12)
            w.writerow([f"V-{i:04d}", vd.isoformat(), bd.isoformat(), wing, tr, wait, consult, staff])


def create_manufacturing_csv(path: Path) -> None:
    rng = random.Random(606)
    lines = ["Line_A", "Line_B", "Line_C"]
    shifts = ["Day", "Night"]
    base = date(2025, 3, 1)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["lot_id", "production_date", "machine_line", "shift", "defect_rate_pct", "throughput_units", "ambient_temp_c"])
        for i in range(1, 161):
            pd = base + timedelta(days=i)
            line = rng.choice(lines)
            sh = rng.choice(shifts)
            temp = round(20.0 + rng.uniform(0, 12.0), 1)
            # Defect rate strongly correlated with ambient_temp_c and higher on Line_C / Night shift
            defect = round(max(0.2, 0.4 * (temp - 19.0) + (2.5 if line == "Line_C" else 0.0) + (1.2 if sh == "Night" else 0.0) + rng.gauss(0, 0.5)), 2)
            units = int(max(100, 520 - defect * 25 + rng.gauss(0, 30)))
            w.writerow([f"LOT-{i:04d}", pd.isoformat(), line, sh, defect, units, temp])


def test_dataset(client: httpx.Client, path: Path) -> None:
    with path.open("rb") as f:
        up = client.post("/api/upload", files={"file": (path.name, f)}, timeout=60.0)
    up.raise_for_status()
    up_d = up.json()
    vid, sid = up_d["dataset_version_id"], up_d["session_id"]

    client.post(f"/api/datasets/versions/{vid}/confirm", json={"sheet_name": up_d.get("sheet_name"), "type_overrides": {}}, timeout=60.0)
    d = client.post("/api/discover", json={"session_id": sid, "dataset_version_id": vid, "force_refresh": True}, timeout=120.0).json()

    k = d["knowledge"]
    print(f"\n==================== {path.name} ====================")
    print(f"Subject: {k.get('subject_area')} | AI={k.get('ai_generated')} | Probes run={d['probes_run']} | Cards={len(d['cards'])}")
    print("Roles:")
    for c in k.get("columns", []):
        dk = f" [{c.get('date_kind')}]" if c.get("date_kind") else ""
        dr = f" ({c.get('direction')})" if c.get("direction") else ""
        print(f"  - {c['name']}: role={c.get('analysis_role')}, agg={c.get('aggregation')}{dr}{dk}")
    print("Cards:")
    for card in d["cards"]:
        print(f"  * [{card.get('score')}] {card['title']}: {card['key_finding']}")
        print(f"    Warnings/Flags: {card.get('reliability_flags')}")
    print("Validated Suggestions:", d.get("suggested_questions"))


def main() -> None:
    client = httpx.Client(base_url=API, timeout=120.0)
    with tempfile.TemporaryDirectory() as tmp:
        clinic_p = Path(tmp) / "clinic_wait_times.csv"
        mfg_p = Path(tmp) / "manufacturing_yield.csv"
        create_clinic_csv(clinic_p)
        create_manufacturing_csv(mfg_p)

        all_files = [
            SAMPLES / "financial_messy.xlsx",
            SAMPLES / "hr_people.csv",
            SAMPLES / "sports_matches.csv",
            SAMPLES / "library_circulation_messy.csv",
            clinic_p,
            mfg_p,
        ]
        for idx, p in enumerate(all_files):
            if idx > 0:
                time.sleep(10)
            test_dataset(client, p)


if __name__ == "__main__":
    main()
