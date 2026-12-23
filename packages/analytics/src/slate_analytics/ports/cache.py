from __future__ import annotations

import time
from typing import Protocol

from slate_analytics.models.result import ExecutePlanResponse


class ResultCache(Protocol):
    def get(self, key: str) -> ExecutePlanResponse | None:
        ...

    def set(self, key: str, response: ExecutePlanResponse, ttl_seconds: int = 86400) -> None:
        ...

    def invalidate_dataset(self, dataset_version_id: str) -> None:
        ...


class NoOpResultCache:
    def get(self, key: str) -> ExecutePlanResponse | None:
        return None

    def set(self, key: str, response: ExecutePlanResponse, ttl_seconds: int = 86400) -> None:
        return None

    def invalidate_dataset(self, dataset_version_id: str) -> None:
        return None


class InMemoryResultCache:
    def __init__(self) -> None:
        self._store: dict[str, tuple[float, ExecutePlanResponse]] = {}
        self.hits: int = 0
        self.misses: int = 0

    def get(self, key: str) -> ExecutePlanResponse | None:
        entry = self._store.get(key)
        if entry is None:
            self.misses += 1
            return None
        expires_at, resp = entry
        if time.monotonic() > expires_at:
            del self._store[key]
            self.misses += 1
            return None
        self.hits += 1
        return resp.model_copy(deep=True)

    def set(self, key: str, response: ExecutePlanResponse, ttl_seconds: int = 86400) -> None:
        self._store[key] = (time.monotonic() + ttl_seconds, response.model_copy(deep=True))

    def invalidate_dataset(self, dataset_version_id: str) -> None:
        to_remove = [
            k for k, (_, v) in self._store.items() if v.dataset_version_id == dataset_version_id
        ]
        for k in to_remove:
            del self._store[k]
