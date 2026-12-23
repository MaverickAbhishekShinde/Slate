from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_samples as gs  # noqa: E402

API = "http://127.0.0.1:8001"


def main() -> None:
    client = httpx.Client(base_url=API, timeout=120.0)
    with tempfile.TemporaryDirectory() as tmp:
        gs.ROOT = Path(tmp)
        datasets = [
            gs.generate_financial_messy_xlsx(),
            gs.generate_hr_csv(),
            gs.generate_sports_csv(),
        ]

        for p in datasets:
            with p.open("rb") as f:
                up = client.post("/api/upload", files={"file": (p.name, f)}, timeout=60.0).json()
            vid, sid = up["dataset_version_id"], up["session_id"]
            client.post(f"/api/datasets/versions/{vid}/confirm", json={"sheet_name": up.get("sheet_name"), "type_overrides": {}})

            outcomes: list[str] = []
            top_findings: list[str] = []
            card_counts: list[int] = []
            flags_seen: list[list[str]] = []

            print(f"\n=== 5x Stability Run: {p.name} ===")
            for run_idx in range(1, 6):
                time.sleep(9)
                d = client.post(
                    "/api/discover",
                    json={"session_id": sid, "dataset_version_id": vid, "force_refresh": True},
                    timeout=120.0,
                ).json()
                po = d["knowledge"].get("primary_outcome")
                cards = d["cards"]
                top_title = cards[0]["title"] if cards else "(none)"
                top_score = cards[0].get("score") if cards else None
                top_flags = cards[0].get("reliability_flags", []) if cards else []
                outcomes.append(str(po))
                top_findings.append(f"[{top_score}] {top_title}")
                card_counts.append(len(cards))
                flags_seen.append(top_flags)
                print(f"  Run {run_idx}: primary_outcome={po} | cards={len(cards)} | top={top_title} ({top_score}) | flags={top_flags}")

            same_po = len(set(outcomes)) == 1
            print(f"  -> primary_outcome consistent across 5 runs: {same_po} ({set(outcomes)})")


if __name__ == "__main__":
    main()
