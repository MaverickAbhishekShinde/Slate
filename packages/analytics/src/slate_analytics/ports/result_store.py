from __future__ import annotations

from typing import Protocol
from slate_analytics.models.result import VerifiedResult


class ResultStore(Protocol):
    def save(self, result: VerifiedResult) -> None:
        ...

    def get(self, result_id: str) -> VerifiedResult | None:
        ...

    def list_by_plan(self, plan_id: str) -> list[VerifiedResult]:
        ...


class InMemoryResultStore:
    def __init__(self) -> None:
        self._results: dict[str, VerifiedResult] = {}

    def save(self, result: VerifiedResult) -> None:
        self._results[result.result_id] = result

    def get(self, result_id: str) -> VerifiedResult | None:
        return self._results.get(result_id)

    def list_by_plan(self, plan_id: str) -> list[VerifiedResult]:
        return [r for r in self._results.values() if r.plan_id == plan_id]
