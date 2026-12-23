from __future__ import annotations

from itertools import combinations
from typing import Any

from slate_analytics.compiler.duckdb_sql import ParameterBag, quote_ident
from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.plan import ExecutionStep
from slate_analytics.models.types import ColumnSchema, RelationSchema, is_numeric
from slate_analytics.ops.definition import CompileContext, CompiledStep, OpDefinition

DEFAULT_MIN_N = 30
MAX_PAIRS = 20


def _resolve_pairs(params: dict[str, Any]) -> list[tuple[str, str]]:
    if params.get("pairs"):
        out = []
        for p in params["pairs"]:
            if isinstance(p, (list, tuple)) and len(p) == 2:
                out.append((str(p[0]), str(p[1])))
            elif isinstance(p, dict) and p.get("a") and p.get("b"):
                out.append((str(p["a"]), str(p["b"])))
        return out[:MAX_PAIRS]
    cols = params.get("columns") or []
    return [(str(a), str(b)) for a, b in combinations(cols, 2)][:MAX_PAIRS]


def validate_correlation(params: dict[str, Any], schema: RelationSchema, path: str) -> list[ValidationError]:
    errors: list[ValidationError] = []
    method = params.get("method", "pearson")
    if method != "pearson":
        errors.append(
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message=f"Only 'pearson' correlation is supported in v1, got '{method}'",
                user_message="Only Pearson correlation is currently supported.",
                path=f"{path}.method",
            )
        )
    pairs = _resolve_pairs(params)
    if not pairs:
        return [
            ValidationError(
                code=ErrorCode.PLAN_INVALID,
                message="correlation requires at least 2 numeric columns or explicit pairs",
                user_message="Correlation requires at least two numeric columns.",
                path=path,
            )
        ]
    seen_cols: set[str] = set()
    for a, b in pairs:
        seen_cols.add(a)
        seen_cols.add(b)
    for col in sorted(seen_cols):
        t = schema.get_type(col)
        if t is None:
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"correlation column '{col}' not found",
                    user_message=f"Column '{col}' does not exist.",
                    path=path,
                )
            )
        elif not is_numeric(t):
            errors.append(
                ValidationError(
                    code=ErrorCode.TYPE_MISMATCH,
                    message=f"correlation requires numeric columns, got {t} for '{col}'",
                    user_message=f"Column '{col}' must be numeric for correlation.",
                    path=path,
                )
            )
    return errors


def schema_correlation(params: dict[str, Any], schema: RelationSchema) -> RelationSchema:
    return RelationSchema(
        columns=[
            ColumnSchema(name="a", logical_type="string"),
            ColumnSchema(name="b", logical_type="string"),
            ColumnSchema(name="coefficient", logical_type="float"),
            ColumnSchema(name="n", logical_type="integer"),
            ColumnSchema(name="method", logical_type="string"),
        ]
    )


def compile_correlation(step: ExecutionStep, input_view: str, ctx: CompileContext) -> CompiledStep:
    bag = ParameterBag()
    pairs = _resolve_pairs(step.params)
    min_n = int(step.params.get("min_n", DEFAULT_MIN_N))
    qv = quote_ident(input_view)
    unions: list[str] = []
    for a, b in pairs:
        qa, qb = quote_ident(a), quote_ident(b)
        a_ph = bag.add(a)
        b_ph = bag.add(b)
        min_ph = bag.add(min_n)
        unions.append(
            f"""
            SELECT
                {a_ph} AS "a",
                {b_ph} AS "b",
                CASE WHEN COUNT(*) FILTER (WHERE {qa} IS NOT NULL AND {qb} IS NOT NULL) >= {min_ph}
                     THEN CAST(CORR(CAST({qa} AS DOUBLE), CAST({qb} AS DOUBLE)) AS DOUBLE)
                     ELSE NULL
                END AS "coefficient",
                CAST(COUNT(*) FILTER (WHERE {qa} IS NOT NULL AND {qb} IS NOT NULL) AS BIGINT) AS "n",
                'pearson' AS "method"
            FROM {qv}
            """
        )
    sql = " UNION ALL ".join(unions)
    return CompiledStep(
        sql=sql,
        params=bag.values,
        output_schema=schema_correlation(step.params, ctx.input_schema),
        stats_notes={"correlation_is_not_causation": True, "min_n": min_n},
    )


CORRELATION_OP = OpDefinition(
    opcode="correlation",
    implemented=True,
    validate_params=validate_correlation,
    output_schema=schema_correlation,
    compile=compile_correlation,
    description="Computes pairwise Pearson correlation with sample size and causation caveat.",
)
