from __future__ import annotations

from slate_analytics.models.config import DEFAULT_CEILINGS, ResourceLimits
from slate_analytics.models.errors import ErrorCode, ValidationError


class ResourceEnforcer:
    def __init__(self, ceilings: ResourceLimits | None = None) -> None:
        self.ceilings = ceilings or DEFAULT_CEILINGS

    def check_limits(self, requested: ResourceLimits) -> list[ValidationError]:
        errors: list[ValidationError] = []
        checks = [
            ("max_rows_scanned", requested.max_rows_scanned, self.ceilings.max_rows_scanned),
            ("max_result_rows", requested.max_result_rows, self.ceilings.max_result_rows),
            ("max_groups", requested.max_groups, self.ceilings.max_groups),
            ("max_bins", requested.max_bins, self.ceilings.max_bins),
            ("max_category_values", requested.max_category_values, self.ceilings.max_category_values),
            ("timeout_ms", requested.timeout_ms, self.ceilings.timeout_ms),
            ("max_memory_mb", requested.max_memory_mb, self.ceilings.max_memory_mb),
        ]
        for field_name, val, ceiling in checks:
            if val > ceiling:
                errors.append(
                    ValidationError(
                        code=ErrorCode.RESOURCE_LIMIT,
                        message=f"resource_limits.{field_name}={val} exceeds system ceiling {ceiling}",
                        user_message=f"Requested {field_name.replace('_', ' ')} exceeds the allowed limit ({ceiling}).",
                        path=f"resource_limits.{field_name}",
                        fix_hint=f"Set {field_name} <= {ceiling}.",
                    )
                )
        return errors

    def effective_memory_limit(self, requested: ResourceLimits) -> str:
        mb = min(requested.max_memory_mb, self.ceilings.max_memory_mb)
        return f"{mb}MB"

    def effective_timeout_seconds(self, requested: ResourceLimits) -> float:
        ms = min(requested.timeout_ms, self.ceilings.timeout_ms)
        return ms / 1000.0
