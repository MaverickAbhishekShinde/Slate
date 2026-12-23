from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1] / "data" / "samples"
ROOT.mkdir(parents=True, exist_ok=True)


def generate_financial_messy_xlsx() -> Path:
    rng = random.Random(42)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Transactions"
    # Title/banner rows above header
    ws.append(["QUARTERLY EXPENSE & REVENUE LEDGER", "", "", "", ""])
    ws.append(["Generated for internal review — FY2025", "", "", "", ""])
    ws.append([])
    ws.append(["Transaction Date", "Business Unit", "Category", "Amount", "Tax Rate"])
    units = ["North America", "Europe", "APAC"]
    cats = ["Cloud Infra", "Subscriptions", "Services", "Hardware"]
    base = date(2025, 1, 1)
    for i in range(120):
        d = base + timedelta(days=rng.randint(0, 330))
        # Mix date formats
        if i % 3 == 0:
            ds = d.strftime("%Y-%m-%d")
        elif i % 3 == 1:
            ds = d.strftime("%m/%d/%Y")
        else:
            ds = d.strftime("%b %d, %Y")
        amt = rng.uniform(500, 15000)
        amt_str = f"${amt:,.2f}"
        if i % 17 == 0:
            amt_str = f"({amt_str})"  # Accounting negative
        tax_str = f"{rng.choice([5, 8, 10, 15, 20])}%"
        ws.append([ds, rng.choice(units), rng.choice(cats), amt_str, tax_str])
        if i % 25 == 0:
            ws.append([None, None, None, None, None])  # blank row

    # Second sheet to test sheet selector
    ws2 = wb.create_sheet("Summary Notes")
    ws2.append(["Metric", "Value"])
    ws2.append(["Currency", "USD"])
    ws2.append(["Fiscal Year", "2025"])

    out = ROOT / "financial_messy.xlsx"
    wb.save(out)
    return out


def generate_hr_csv() -> Path:
    rng = random.Random(101)
    out = ROOT / "hr_people.csv"
    depts = ["Engineering", "Design", "Operations", "Support", "People"]
    levels = ["L1", "L2", "L3", "L4", "L5"]
    base = date(2019, 1, 1)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "employee_id",
                "email",
                "phone",
                "department",
                "level",
                "age",
                "tenure_years",
                "annual_salary",
                "satisfaction_score",
                "hire_date",
                "attrited",
            ]
        )
        for i in range(1, 201):
            dept = rng.choice(depts)
            lvl = rng.choice(levels)
            lvl_num = int(lvl[1])
            salary = round(55000 + lvl_num * 22000 + rng.uniform(-8000, 12000) + (15000 if dept == "Engineering" else 0), 2)
            sat = round(max(1.0, min(5.0, 2.8 + 0.3 * lvl_num + rng.uniform(-1.0, 1.0))), 2)
            hire = base + timedelta(days=rng.randint(0, 2000))
            w.writerow(
                [
                    f"EMP-{i:04d}",
                    f"person{i}@example-corp.test",
                    f"+1-555-010-{i:04d}",
                    dept,
                    lvl,
                    rng.randint(22, 62),
                    round(rng.uniform(0.3, 8.5), 1),
                    salary,
                    sat,
                    hire.isoformat(),
                    "true" if (sat < 2.8 and rng.random() < 0.6) or rng.random() < 0.08 else "false",
                ]
            )
    return out


def generate_sports_csv() -> Path:
    rng = random.Random(202)
    out = ROOT / "sports_matches.csv"
    teams = ["Apex", "Comets", "Dynamos", "Falcons", "Giants", "Harriers"]
    venues = ["Home", "Away"]
    base = date(2025, 2, 1)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["match_id", "match_date", "team", "venue", "points_scored", "assists", "turnovers", "possession_pct", "win"])
        for i in range(1, 181):
            team = rng.choice(teams)
            venue = rng.choice(venues)
            pts = int(rng.gauss(82 if team in ("Apex", "Comets") else 70, 11) + (5 if venue == "Home" else 0))
            pts = max(40, pts)
            assists = max(5, int(pts * 0.24 + rng.gauss(0, 3)))
            turnovers = max(2, int(rng.gauss(12, 4)))
            poss = round(max(30.0, min(70.0, 50.0 + (pts - 75) * 0.4 + rng.gauss(0, 4))), 1)
            win = "yes" if pts >= 78 else "no"
            md = base + timedelta(days=i * 2)
            w.writerow([f"M-{i:04d}", md.isoformat(), team, venue, pts, assists, turnovers, poss, win])
    return out


def generate_library_messy_csv() -> Path:
    rng = random.Random(303)
    out = ROOT / "library_circulation_messy.csv"
    branches = ["Central", "Riverside", "Hilltop", "Eastside"]
    genres = ["History", "Science", "Fiction", "Biography", "Art"]
    base = date(2025, 1, 1)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["City Library Circulation Report 2025", "", "", "", ""])
        w.writerow([])
        w.writerow(["Checkout Date", "Branch", "Genre", "Loans", "Late Fees"])
        for i in range(100):
            d = base + timedelta(days=rng.randint(0, 300))
            ds = d.strftime("%d/%m/%Y") if i % 2 == 0 else d.isoformat()
            loans = rng.randint(5, 150)
            fee = f"${rng.uniform(0, 45):.2f}" if i % 4 != 0 else "N/A"
            w.writerow([ds, rng.choice(branches), rng.choice(genres), loans, fee])
            if i % 20 == 0:
                w.writerow(["", "", "", "", ""])
    return out


if __name__ == "__main__":
    for fn in (
        generate_financial_messy_xlsx,
        generate_hr_csv,
        generate_sports_csv,
        generate_library_messy_csv,
    ):
        p = fn()
        print(f"Generated {p}")
