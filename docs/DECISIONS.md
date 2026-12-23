# SLATE — Architectural Decisions

This document records design decisions made when resolving ambiguities or gaps across the source specifications.

## D1. Decimal Type Promotion Rules
Source: User specification (not defined in `docs/02_ANALYTICS_ENGINE.md`).
- `decimal` stays `decimal` for `sum`, `min`, `max`, and `add`/`sub`/`mul` between `decimal` and `integer` (or `decimal` and `decimal`).
- `decimal` mixed with `float` becomes `float`.
- `div` involving `decimal` (or `integer`) becomes `float`.

## D2. Package & Build Scope Override
`docs/03_ANALYTICS_ENGINE_PHASE_1_IMPLEMENTATION.md` specifies one milestone per task and no frontend/AI/ingestion in Phase 1. Per the rebuild prompt, this run builds the full MVP including all MUST operations (`docs/02_ANALYTICS_ENGINE.md` §6.1), API, ingestion, Knowledge Engine, AI layer, autonomous first analysis, and Next.js frontend. The package layout and invariants from docs 02 and 03 remain intact.

## D3. Persistence Adapter (SQLite + PostgreSQL-Ready)
`psql` and `redis-server` are not pre-installed in this environment. Rather than using ephemeral in-memory storage that loses state on restart, the API implements a repository interface with:
- SQLite persistent file store (`DATABASE_URL=sqlite:///./data/slate.db`) as the default zero-dependency local persistence so investigations survive restarts and reloads.
- PostgreSQL-compatible SQL schema / adapter via `DATABASE_URL` when PostgreSQL is configured.
- In-memory adapter for unit tests.
- Redis cache deferred behind the `ResultCache` interface (`InMemoryResultCache` active by default).

## D4. DuckDB Only for Plan Execution; Polars Only for Ingestion & Profiling
Enforced by module boundary: `packages/analytics` does not import `polars` anywhere in `execution/`, `compiler/`, or `ops/`. `apps/api/src/slate_api/ingestion` and `knowledge` use Polars and PyArrow/OpenPyXL for parsing, normalization, and profiling only.

## D5. PII Masking Before AI Calls
Before any sample values are sent to the LLM (for dataset understanding or insight context), the Knowledge Engine detects likely PII columns by column-name patterns (e.g., email, phone, ssn, passport, credit card, address, dob, national_id, password, token, secret) and value regex patterns (emails, phone numbers, SSN-like patterns). Values in those columns are replaced with masked tokens such as `[REDACTED_EMAIL]` or `[REDACTED]` before leaving the process.

## D6. Grounded Numeric Claims & "How was this calculated?"
Every Insight and Analysis Card references one or more `result_id` values produced by `VerifiedResult`. The insight prompt receives only verified previews/digests and reliability flags. Every Analysis Card exposes a structured `working` payload (steps, filters, rows used, warnings, reliability flags, engine version, duration) rendered in the UI under "How was this calculated?".

## D7. Canonicalization & Determinism
- Execution plans are canonicalized by sorting object keys and ordering steps topologically (with `step_id` tie-breaking).
- Sort operations append a deterministic `row_hash` tie-breaker (`hash(*)`) so pagination and top-N rankings remain reproducible across runs when `duckdb_threads=1`.
- `content_hash` ignores wall-clock metadata (`created_at`, `duration_ms`).

## D8. Messy File Ingestion
CSV and Excel ingestion automatically handles:
- Multiple Excel sheets (sheet selector returned on upload preview before committing/re-running).
- Title/banner rows above the real header row (detected heuristically by density and non-null string ratio).
- Blank rows skipped.
- Numbers formatted as text with currency symbols (`$`, `€`, `£`, `₹`, commas, parentheses for negatives, trailing `%`).
- Mixed date formats (ISO, US `MM/DD/YYYY`, EU `DD/MM/YYYY` where unambiguous, month names).
- Every transformation or unreadable value is logged in an `IngestionChange[]` list shown to the user during the data check.
