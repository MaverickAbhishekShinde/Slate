# slate-analytics

Deterministic DuckDB-backed Analytics Engine for SLATE.
Executes validated `slate-analytics-1` JSON IR plans over sandboxed Parquet files and produces `VerifiedResult` artifacts with provenance, content hashes, warnings, and reliability flags.

## Invariants
- Never imports Polars in execution, compiler, or operation paths.
- Invalid plans never execute.
- All literals passed as bound parameters; identifiers strictly validated and quoted.
