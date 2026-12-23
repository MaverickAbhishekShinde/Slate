# SLATE — Known Issues

Updated continuously during development and verification.

- **PostgreSQL & Redis not installed locally**: Default metadata persistence uses SQLite (`DATABASE_URL=sqlite:///./data/slate.db`) with a PostgreSQL-compatible SQLAlchemy schema; caching uses `InMemoryResultCache` behind the `ResultCache` interface.
- **Gemini Free Tier Rate Limit (15 RPM)**: Rapidly firing >7 questions/minute on the free tier can trigger `429 RESOURCE_EXHAUSTED`. `GeminiProvider` includes automatic retry/backoff for transient 429/503 responses.
- **Date column PII regex overlap**: `PHONE_VALUE_RE` in `knowledge/pii.py` can match ISO date strings (`YYYY-MM-DD`), tagging a date column as `PII masked` in Data Check; harmless for analytics because `min`/`max` and `logical_type=date` are still preserved.
- **DuckDB 2.x minor warning**: `cur.to_arrow_table()` emits a `UserWarning` suggesting `con.sql(query).to_arrow_table()` when executing parameterized steps.
- **Vega-Lite build warning**: `next build` logs an optional `Module not found: Can't resolve 'canvas'` warning from `vega-canvas` (browser runtime uses SVG renderer, so this does not affect the browser).
