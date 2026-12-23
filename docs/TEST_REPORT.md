# SLATE — Test Report

**Date:** 2026-12-22  
**Environment:** macOS (arm64), Python 3.14.7, DuckDB 2.0.1, Polars 2.2.0, Node v26.7.0, Next.js 15.5.31, Gemini model `gemini-3.5-flash-lite`

---

## 1. Analytics Engine & API Unit/Golden/E2E Tests (`pytest`)
Command: `.venv/bin/pytest packages/analytics/tests apps/api/tests -v`

- **Result:** `packages/analytics/tests`: **18 passed, 0 failed** in 0.24s (including 5 new value-checking golden tests in [test_missing_op_values.py](file:///Users/abhishekshinde/Slate/packages/analytics/tests/golden/test_missing_op_values.py) for `select`, `distribution`, `correlation`, `anomaly_score`, and `describe`).
- All 16 MUST operations (`select`, `filter`, `derive`, `aggregate`, `sort`, `limit`, `rank`, `share`, `change`, `compare`, `time_bucket`, `distribution`, `percentile`, `correlation`, `anomaly_score`, `describe`) now have dedicated value-checking tests.
- `apps/api/tests/test_api_e2e.py`: **3 passed, 0 failed** (messy Excel multi-sheet + cleaning, HR PII masking + discovery, and 15 independent plain-Python checks on `sports_matches.csv`).

---

## 2. Live Gemini Automatic First Analysis (No Question)
Script: `.venv/bin/python scripts/verify_live_ai.py` against live `uvicorn` (`gemini-3.5-flash-lite`).

### 2.1 `financial_messy.xlsx`
- **Subject area:** `Transactions` (`ai_generated: true`)
- **Row grain:** A single transaction associated with a business unit and product category.
- **Column meanings:**
  - `Transaction_Date` (`date`, `summable=False`): The date when the transaction occurred
  - `Business_Unit` (`dimension`, `summable=False`): The regional or operational business unit handling the transaction
  - `Category` (`dimension`, `summable=False`): The product or service category of the transaction
  - `Amount` (`metric`, `summable=True`): The monetary value of the transaction
  - `Tax_Rate` (`rate`, `summable=False`): The tax rate applied to the transaction
- **Findings (5 cards):**
  - Negative Amount Anomalies in Hardware: Three hardware transactions contain unusual negative amounts down to `-14929.67`.
  - Distribution of Amount: Distribution coefficient of variation: `0.84`
  - Category Share Concentration: Services leads product categories with `33.2%` of the total amount share.
  - Business Unit Distribution: North America accounts for the largest business unit share at `36.5%`.
  - Relationships between numeric measures: Pearson `r = -0.065` between `Amount` and `Tax_Rate` (`n=120`)

### 2.2 `hr_people.csv`
- **Subject area:** `Human Resources` (`ai_generated: true`)
- **Row grain:** Each row represents an individual employee within the organization.
- **Column meanings:**
  - `employee_id` (`identifier`, `summable=False`): Unique identifier for the employee
  - `email` (`text`, `summable=False`, PII masked): Employee email address
  - `phone` (`text`, `summable=False`, PII masked): Employee phone number
  - `department` (`dimension`, `summable=False`): Organizational department the employee belongs to
  - `level` (`dimension`, `summable=False`): Job hierarchy level of the employee
  - `age` (`attribute`, `summable=False`): Age of the employee in years
  - `tenure_years` (`attribute`, `summable=False`): Number of years the employee has been with the company
  - `annual_salary` (`metric`, `summable=True`): Annual monetary compensation for the employee
  - `satisfaction_score` (`metric`, `summable=False`): Employee satisfaction rating score
  - `hire_date` (`date`, `summable=False`): Date when the employee was hired
  - `attrited` (`flag`, `summable=False`): Flag indicating whether the employee has left the company
- **Findings (5 cards):**
  - Salary and Satisfaction Correlation: Annual salary shows a moderate positive relationship with employee satisfaction scores (`r = 0.5428`, `n = 200`).
  - Distribution of `satisfaction_score`: Distribution coefficient of variation: `0.48`
  - Distribution of `annual_salary`: Distribution coefficient of variation: `0.40`
  - Salary Concentration by Job Level: Level L4 holds the largest share of total annual salary at `27.16%` across 47 employees.
  - Salary Distribution Across Departments: Design represents the largest department payroll share at `25.01%` (`$6,257,921.49` total salary).

### 2.3 `sports_matches.csv`
- **Subject area:** `sports analytics` (`ai_generated: true`)
- **Row grain:** A single row represents a team's performance statistics in a specific match.
- **Column meanings:**
  - `match_id` (`identifier`, `summable=False`): Unique identifier for the match
  - `match_date` (`date`, `summable=False`): Date when the match took place
  - `team` (`dimension`, `summable=False`): Name of the team
  - `venue` (`dimension`, `summable=False`): Indicates whether the match was played at Home or Away
  - `points_scored` (`metric`, `summable=True`): Total points scored by the team in the match
  - `assists` (`metric`, `summable=True`): Total assists recorded by the team in the match
  - `turnovers` (`metric`, `summable=True`): Total turnovers committed by the team in the match
  - `possession_pct` (`rate`, `summable=False`): Percentage of possession held by the team during the match
  - `win` (`flag`, `summable=False`): Boolean flag indicating whether the team won the match
- **Findings (5 cards):**
  - Anomalous High-Scoring Performance by the Comets: The Comets recorded an unusual high of `113` points scored in a single match with `65.0%` possession.
  - Unusual values in `assists`: 3 unusual rows flagged out of 3 scanned
  - Strong Correlation Between Possession and Points Scored: Possession percentage strongly correlates with higher points scored across matches (`r = 0.760`).
  - Distribution of `assists`: Distribution coefficient of variation: `0.72`
  - Distribution of `points_scored`: Distribution coefficient of variation: `0.68`

---

## 3. Live 15-Question Verification via `/api/ask` (`gemini-3.5-flash-lite` + DuckDB)
Dataset: `sports_matches.csv` (180 rows). **Result: 15/15 PASSED.**

| # | Question | Verified Result | Expected (Plain Python) | Status |
|---|---|---|---|---|
| 1 | How many matches are in the dataset? | `{'match_count': 180}` | `180` | PASS |
| 2 | What is the total points_scored across all matches? | `{'total_points_scored': 13696}` | `13696` | PASS |
| 3 | What is the average points_scored per match? | `{'avg_points_scored': 76.08888888888889}` | `76.0889` | PASS |
| 4 | What is the median points_scored? | `{'median_points_scored': 77.0}` | `77.0` | PASS |
| 5 | What is the minimum points_scored? | `{'min_points_scored': 40}` | `40` | PASS |
| 6 | What is the maximum points_scored? | `{'max_points_scored': 113}` | `113` | PASS |
| 7 | What is the total assists across all matches? | `{'total_assists': 3137}` | `3137` | PASS |
| 8 | What is the average turnovers per match? | `{'avg_turnovers': 11.777777777777779}` | `11.7778` | PASS |
| 9 | How many distinct teams are there? | `{'distinct_teams_count': 6}` | `6` | PASS |
| 10 | Which team has the highest total points_scored and what is their total? | `{'team': 'Comets', 'total_points': 3011}` | `{'team': 'Comets', 'total': 3011}` | PASS |
| 11 | Which team has the lowest total points_scored? | `{'team': 'Harriers', 'total_points_scored': 1409}` | `Harriers` | PASS |
| 12 | What is the average points_scored for Home matches vs Away matches? | `Away: 73.5190, Home: 78.0990` | `Home: 78.099, Away: 73.519` | PASS |
| 13 | What is the Pearson correlation between points_scored and possession_pct? | `coefficient: 0.7601710333118972, n: 180` | `0.7602` | PASS |
| 14 | How many matches had points_scored >= 90? | `{'match_count': 26}` | `26` | PASS |
| 15 | How many matches were won (win = true)? | `{'matches_won_count': 81}` | `81` | PASS |

---

## 4. Real Browser E2E Test (Headless Google Chrome via Playwright)
Script: `.venv/bin/python scripts/browser_e2e.py` against `http://localhost:3000` and `http://127.0.0.1:8000` (41s).

1. **Upload:** Uploaded `sports_matches.csv`; Data Check screen rendered (`180 rows · 9 columns`) -> [01_data_check.png](file:///Users/abhishekshinde/Slate/docs/screenshots/01_data_check.png)
2. **Automatic Discovery:** Clicked "Confirm & Run Automatic Analysis"; 5 Auto-Discovery cards and Vega-Lite charts rendered -> [02_discovery.png](file:///Users/abhishekshinde/Slate/docs/screenshots/02_discovery.png)
3. **Ask Question:** Asked `Which team has the highest total points_scored?`; Answer card #6 rendered -> [03_ask_answer.png](file:///Users/abhishekshinde/Slate/docs/screenshots/03_ask_answer.png)
4. **Follow-up & Working:** Asked `Compare Home vs Away average points_scored`; Answer card #7 rendered with Vega-Lite bar chart and expanded "How was this calculated?" -> [04_followup_working.png](file:///Users/abhishekshinde/Slate/docs/screenshots/04_followup_working.png)
5. **Reload Persistence:** Reloaded page (`page.reload()`); all 7 Analysis Cards and the full Investigation Timeline remained intact -> [05_after_reload.png](file:///Users/abhishekshinde/Slate/docs/screenshots/05_after_reload.png)

---

## 5. 2,000,000-Row Benchmark
Command: `.venv/bin/python scripts/benchmark_2m.py`
- Parquet generation (2,000,000 rows, 8.8 MB): `0.09s`
- Grouped Aggregate (`sum`/`mean`/`count` by region): `15.6 ms` (`rows_out=5`)
- Time Bucket (`month`) + Aggregate + Share: `35.7 ms` (`rows_out=12`)
- Pearson Correlation (2M pairs): `28.0 ms` (`rows_out=1`)

---

## 6. Issues Found & Fixed During Verification
1. **Default Gemini model `gemini-2.5-flash` returned `404 NOT_FOUND` for new keys:** Updated default `GEMINI_MODEL` in `config.py`, `gemini.py`, and `.env.example` to `gemini-3.5-flash-lite`.
2. **Free-tier rate limits (`429 RESOURCE_EXHAUSTED` / `503 UNAVAILABLE`) under burst requests:** Added exponential backoff retry in `GeminiProvider.generate_json()` and 8s pacing in `scripts/verify_live_ai.py`.
3. **DuckDB `SUM(BIGINT)` returned `Decimal`/string in JSON:** Fixed `aggregate.py` to cast `SUM` on `integer` columns to `BIGINT`, preserving integer JSON types.
