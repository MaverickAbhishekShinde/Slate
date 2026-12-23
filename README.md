# SLATE — AI-Native Data Analytics Platform

SLATE lets you upload a CSV or Excel file, automatically profiles and discovers verified findings, lets you ask questions in plain language, and investigates further in a persistent analytical workspace.

## Core Architecture
```text
Upload → Ingestion (Parquet + checksum + change log) → Knowledge Engine (Polars profile + PII masking)
Question → AI Planner (slate-analytics-1 JSON IR) → Validator (≤2 replans) → DuckDB Executor → VerifiedResult
VerifiedResult → Insight + Vega-Lite chart + "How was this calculated?" → Analysis Card → Canvas + Timeline
```

### Non-negotiable invariants
1. The LLM never calculates. Every number shown comes from a `VerifiedResult` produced by DuckDB.
2. The LLM emits only `slate-analytics-1` JSON plans — never SQL or Python.
3. Invalid plans never execute, even partially.
4. DuckDB is the sole plan executor. Polars is strictly confined to ingestion and profiling.
5. No domain templates; works across arbitrary tabular datasets.

## Repository Layout
- `packages/analytics`: Standalone Python analytics engine (`slate-analytics`) with Pydantic IR, ordered validator pipeline, all 16 MUST operations (`select`, `filter`, `derive`, `aggregate`, `sort`, `limit`, `rank`, `share`, `change`, `compare`, `time_bucket`, `distribution`, `percentile`, `correlation`, `anomaly_score`, `describe`), DuckDB executor, canonical hashing, caching, and discovery probes.
- `apps/api`: FastAPI backend (`slate-api`) with messy CSV/Excel ingestion, Polars profiling, PII masking, versioned prompts (`apps/api/prompts/`), Gemini provider interface, planner with ≤2 replans, insight + Vega-Lite builder, autonomous first analysis, and SQLAlchemy persistence (SQLite default, PostgreSQL-ready via `DATABASE_URL`).
- `apps/web`: Next.js + TypeScript + Tailwind + Vega-Lite workspace with collapsible sidebar, data check screen, Analysis Cards, "How was this calculated?", Canvas, and Investigation Timeline.
- `data/samples`: Sample datasets (`financial_messy.xlsx`, `hr_people.csv`, `sports_matches.csv`, `library_circulation_messy.csv`).
- `scripts/`: `generate_samples.py` and `benchmark_2m.py`.
- `docs/`: `DECISIONS.md`, `KNOWN_ISSUES.md`, `TEST_REPORT.md`.

## Setup & Run Commands

### 1. Environment variables
```bash
cp .env.example .env
# Edit .env and add your GEMINI_API_KEY (optional for deterministic discovery, required for plain-language Q&A)
```

### 2. Python environment (`packages/analytics` + `apps/api`)
```bash
uv venv .venv
uv pip install --python .venv/bin/python -e "packages/analytics[dev]" fastapi uvicorn python-multipart polars openpyxl python-dotenv httpx google-genai sqlalchemy
uv pip install --python .venv/bin/python --no-deps -e apps/api
```

### 3. Run the API server
```bash
.venv/bin/uvicorn slate_api.main:app --reload --port 8000
```

### 4. Run the Next.js frontend
```bash
npm --prefix apps/web install
npm --prefix apps/web run dev
```
Open http://localhost:3000.

## Testing & Benchmarks
```bash
# Generate sample datasets
.venv/bin/python scripts/generate_samples.py

# Run all analytics engine + API end-to-end tests
.venv/bin/pytest packages/analytics/tests apps/api/tests -v

# Run 2,000,000-row DuckDB benchmark
.venv/bin/python scripts/benchmark_2m.py

# Build frontend
npm --prefix apps/web run build
```
