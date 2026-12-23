from __future__ import annotations

from slate_analytics.models.errors import ErrorCode, ValidationError
from slate_analytics.models.expr import (
    AndPredicate,
    BinaryExpr,
    CastExpr,
    CoalesceExpr,
    ColExpr,
    ComparisonPredicate,
    DatePartExpr,
    DateTruncExpr,
    Expr,
    IsNotNullPredicate,
    IsNullPredicate,
    LiteralExpr,
    NegExpr,
    NotPredicate,
    OrPredicate,
    Predicate,
)
from slate_analytics.models.types import (
    LogicalType,
    RelationSchema,
    is_numeric,
    is_temporal,
    promote_arithmetic,
    types_comparable,
)


def infer_expr_type(
    expr: Expr,
    schema: RelationSchema,
    path: str = "expr",
) -> tuple[LogicalType | None, list[ValidationError]]:
    errors: list[ValidationError] = []

    if isinstance(expr, ColExpr):
        col_type = schema.get_type(expr.name)
        if col_type is None:
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"Column '{expr.name}' not found in input schema",
                    user_message=f"Column '{expr.name}' does not exist in this dataset step.",
                    path=path,
                    fix_hint=f"Available columns: {', '.join(schema.column_names())}",
                )
            )
            return None, errors
        return col_type, errors

    if isinstance(expr, LiteralExpr):
        return expr.value_type, errors

    if isinstance(expr, BinaryExpr):
        lt, le = infer_expr_type(expr.left, schema, f"{path}.left")
        rt, re = infer_expr_type(expr.right, schema, f"{path}.right")
        errors.extend(le)
        errors.extend(re)
        if lt is None or rt is None:
            return None, errors
        if not (is_numeric(lt) and is_numeric(rt)):
            errors.append(
                ValidationError(
                    code=ErrorCode.TYPE_MISMATCH,
                    message=f"Binary op '{expr.kind}' requires numeric operands, got {lt} and {rt}",
                    user_message=f"Cannot perform '{expr.kind}' on {lt} and {rt} values.",
                    path=path,
                    fix_hint="Cast operands to integer, decimal, or float before arithmetic.",
                )
            )
            return None, errors
        return promote_arithmetic(lt, rt, expr.kind), errors

    if isinstance(expr, NegExpr):
        t, e = infer_expr_type(expr.expr, schema, f"{path}.expr")
        errors.extend(e)
        if t is None:
            return None, errors
        if not is_numeric(t):
            errors.append(
                ValidationError(
                    code=ErrorCode.TYPE_MISMATCH,
                    message=f"Unary negation requires numeric operand, got {t}",
                    user_message=f"Cannot negate a {t} value.",
                    path=path,
                )
            )
            return None, errors
        return t, errors

    if isinstance(expr, CastExpr):
        t, e = infer_expr_type(expr.expr, schema, f"{path}.expr")
        errors.extend(e)
        if expr.to == "unknown":
            errors.append(
                ValidationError(
                    code=ErrorCode.TYPE_MISMATCH,
                    message="Cannot cast to 'unknown' logical type",
                    user_message="Invalid target type for conversion.",
                    path=f"{path}.to",
                )
            )
            return None, errors
        if t is None:
            return None, errors
        return expr.to, errors

    if isinstance(expr, CoalesceExpr):
        inferred_types: list[LogicalType] = []
        for idx, item in enumerate(expr.items):
            t, e = infer_expr_type(item, schema, f"{path}.items[{idx}]")
            errors.extend(e)
            if t is not None and t != "unknown":
                inferred_types.append(t)
        if errors:
            return None, errors
        if not inferred_types:
            return "unknown", errors
        result_type = inferred_types[0]
        for other in inferred_types[1:]:
            if other == result_type:
                continue
            if is_numeric(result_type) and is_numeric(other):
                if result_type == "float" or other == "float":
                    result_type = "float"
                elif result_type == "decimal" or other == "decimal":
                    result_type = "decimal"
                else:
                    result_type = "integer"
            elif is_temporal(result_type) and is_temporal(other):
                result_type = "timestamp"
            else:
                errors.append(
                    ValidationError(
                        code=ErrorCode.TYPE_MISMATCH,
                        message=f"Coalesce items have incompatible types: {result_type} and {other}",
                        user_message="Fallback values must have compatible types.",
                        path=path,
                    )
                )
                return None, errors
        return result_type, errors

    if isinstance(expr, DateTruncExpr):
        t, e = infer_expr_type(expr.expr, schema, f"{path}.expr")
        errors.extend(e)
        if t is None:
            return None, errors
        if not is_temporal(t):
            errors.append(
                ValidationError(
                    code=ErrorCode.TYPE_MISMATCH,
                    message=f"date_trunc requires date or timestamp, got {t}",
                    user_message="Date truncation can only be used on date or timestamp columns.",
                    path=path,
                )
            )
            return None, errors
        return t, errors

    if isinstance(expr, DatePartExpr):
        t, e = infer_expr_type(expr.expr, schema, f"{path}.expr")
        errors.extend(e)
        if t is None:
            return None, errors
        if not is_temporal(t):
            errors.append(
                ValidationError(
                    code=ErrorCode.TYPE_MISMATCH,
                    message=f"date_part requires date or timestamp, got {t}",
                    user_message="Date part extraction requires a date or timestamp column.",
                    path=path,
                )
            )
            return None, errors
        if expr.part == "hour" and t != "timestamp":
            errors.append(
                ValidationError(
                    code=ErrorCode.TYPE_MISMATCH,
                    message="date_part 'hour' is only valid for timestamp columns",
                    user_message="Hour extraction requires a timestamp column with time information.",
                    path=path,
                )
            )
            return None, errors
        return "integer", errors

    errors.append(
        ValidationError(
            code=ErrorCode.PLAN_INVALID,
            message=f"Unsupported expression node: {type(expr).__name__}",
            user_message="Unsupported calculation expression.",
            path=path,
        )
    )
    return None, errors


def _infer_scalar_type(val: object) -> LogicalType:
    if val is None:
        return "unknown"
    if isinstance(val, bool):
        return "boolean"
    if isinstance(val, int):
        return "integer"
    if isinstance(val, float):
        return "float"
    if isinstance(val, str):
        return "string"
    return "unknown"


def validate_predicate(
    pred: Predicate,
    schema: RelationSchema,
    path: str = "predicate",
) -> list[ValidationError]:
    errors: list[ValidationError] = []

    if isinstance(pred, (AndPredicate, OrPredicate)):
        for idx, arg in enumerate(pred.args):
            errors.extend(validate_predicate(arg, schema, f"{path}.args[{idx}]"))
        return errors

    if isinstance(pred, NotPredicate):
        return validate_predicate(pred.arg, schema, f"{path}.arg")

    if isinstance(pred, (IsNullPredicate, IsNotNullPredicate)):
        if not schema.has_column(pred.column):
            errors.append(
                ValidationError(
                    code=ErrorCode.COLUMN_NOT_FOUND,
                    message=f"Column '{pred.column}' not found in input schema",
                    user_message=f"Column '{pred.column}' does not exist in this dataset step.",
                    path=f"{path}.column",
                    fix_hint=f"Available columns: {', '.join(schema.column_names())}",
                )
            )
        return errors

    if isinstance(pred, ComparisonPredicate):
        # Resolve left side
        if isinstance(pred.left, str):
            left_type = schema.get_type(pred.left)
            if left_type is None:
                errors.append(
                    ValidationError(
                        code=ErrorCode.COLUMN_NOT_FOUND,
                        message=f"Column '{pred.left}' not found in input schema",
                        user_message=f"Column '{pred.left}' does not exist in this dataset step.",
                        path=f"{path}.left",
                        fix_hint=f"Available columns: {', '.join(schema.column_names())}",
                    )
                )
                return errors
        else:
            left_type, le = infer_expr_type(pred.left, schema, f"{path}.left")
            errors.extend(le)
            if left_type is None:
                return errors

        if pred.op == "contains":
            if left_type != "string":
                errors.append(
                    ValidationError(
                        code=ErrorCode.TYPE_MISMATCH,
                        message=f"'contains' requires a string column, got {left_type}",
                        user_message="Text matching ('contains') can only be used on text columns.",
                        path=path,
                    )
                )
            if not isinstance(pred.right, str):
                errors.append(
                    ValidationError(
                        code=ErrorCode.TYPE_MISMATCH,
                        message="'contains' requires a string right-hand value",
                        user_message="Text matching requires a text search term.",
                        path=f"{path}.right",
                    )
                )
            return errors

        if pred.op == "in":
            if not isinstance(pred.right, list) or len(pred.right) == 0:
                errors.append(
                    ValidationError(
                        code=ErrorCode.PLAN_INVALID,
                        message="'in' predicate requires a non-empty list on right side",
                        user_message="List filter must include at least one value.",
                        path=f"{path}.right",
                    )
                )
            return errors

        if pred.op == "between":
            if not isinstance(pred.right, list) or len(pred.right) != 2:
                errors.append(
                    ValidationError(
                        code=ErrorCode.PLAN_INVALID,
                        message="'between' predicate requires a 2-element list [low, high]",
                        user_message="Range filter must include a start and end value.",
                        path=f"{path}.right",
                    )
                )
            return errors

        # Scalar/expr comparisons: eq, neq, lt, lte, gt, gte
        if isinstance(pred.right, list):
            errors.append(
                ValidationError(
                    code=ErrorCode.PLAN_INVALID,
                    message=f"Predicate '{pred.op}' does not accept a list value",
                    user_message="Invalid comparison filter value.",
                    path=f"{path}.right",
                )
            )
            return errors

        if hasattr(pred.right, "kind"):
            # Expr
            right_type, re = infer_expr_type(pred.right, schema, f"{path}.right")  # type: ignore[arg-type]
            errors.extend(re)
            if right_type is not None and not types_comparable(left_type, right_type):
                errors.append(
                    ValidationError(
                        code=ErrorCode.TYPE_MISMATCH,
                        message=f"Cannot compare {left_type} with {right_type}",
                        user_message=f"Cannot compare {left_type} and {right_type} values.",
                        path=path,
                    )
                )
        else:
            right_type = _infer_scalar_type(pred.right)
            if pred.right is not None:
                # Allow string literals compared to date/timestamp columns (ISO date strings)
                if is_temporal(left_type) and right_type == "string":
                    return errors
                if not types_comparable(left_type, right_type):
                    errors.append(
                        ValidationError(
                            code=ErrorCode.TYPE_MISMATCH,
                            message=f"Cannot compare {left_type} with {right_type} literal",
                            user_message=f"Filter value type ({right_type}) does not match column type ({left_type}).",
                            path=path,
                        )
                    )
        return errors

    return errors
