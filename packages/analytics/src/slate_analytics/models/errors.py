from __future__ import annotations

from enum import Enum
from pydantic import BaseModel


class ErrorCode(str, Enum):
    PLAN_INVALID = "PLAN_INVALID"
    COLUMN_NOT_FOUND = "COLUMN_NOT_FOUND"
    TYPE_MISMATCH = "TYPE_MISMATCH"
    EMPTY_INPUT = "EMPTY_INPUT"
    RESOURCE_LIMIT = "RESOURCE_LIMIT"
    TIMEOUT = "TIMEOUT"
    ENGINE_FAILURE = "ENGINE_FAILURE"
    DATASET_UNAVAILABLE = "DATASET_UNAVAILABLE"
    UNAUTHORIZED = "UNAUTHORIZED"


class ValidationError(BaseModel):
    code: ErrorCode
    message: str
    user_message: str
    path: str | None = None
    fix_hint: str | None = None


class SlateAnalyticsError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        user_message: str | None = None,
        path: str | None = None,
        fix_hint: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.user_message = user_message or message
        self.path = path
        self.fix_hint = fix_hint

    def to_validation_error(self) -> ValidationError:
        return ValidationError(
            code=self.code,
            message=self.message,
            user_message=self.user_message,
            path=self.path,
            fix_hint=self.fix_hint,
        )
