from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol

from slate_analytics.models.catalog import DatasetCatalogSnapshot
from slate_analytics.models.errors import ErrorCode, SlateAnalyticsError


class DatasetResolver(Protocol):
    def resolve(self, dataset_id: str, dataset_version_id: str) -> DatasetCatalogSnapshot:
        ...

    def assert_in_sandbox(self, parquet_uri: str) -> None:
        ...


class LocalDatasetResolver:
    def __init__(self, sandbox_root: str | Path) -> None:
        self.sandbox_root = Path(sandbox_root).resolve()
        self._catalog: dict[tuple[str, str], DatasetCatalogSnapshot] = {}

    def register(self, snapshot: DatasetCatalogSnapshot) -> None:
        self.assert_in_sandbox(snapshot.parquet_uri)
        self._catalog[(snapshot.dataset_id, snapshot.dataset_version_id)] = snapshot

    def assert_in_sandbox(self, parquet_uri: str) -> None:
        path = parquet_uri
        if path.startswith("file://"):
            path = path[len("file://"):]
        resolved = Path(path).resolve()
        try:
            resolved.relative_to(self.sandbox_root)
        except ValueError as exc:
            raise SlateAnalyticsError(
                code=ErrorCode.UNAUTHORIZED,
                message=f"Parquet path '{resolved}' escapes sandbox '{self.sandbox_root}'",
                user_message="Access to the requested dataset file is not permitted.",
            ) from exc

    def resolve(self, dataset_id: str, dataset_version_id: str) -> DatasetCatalogSnapshot:
        key = (dataset_id, dataset_version_id)
        snap = self._catalog.get(key)
        if snap is None:
            raise SlateAnalyticsError(
                code=ErrorCode.DATASET_UNAVAILABLE,
                message=f"Dataset ({dataset_id}, {dataset_version_id}) not found in resolver",
                user_message="The requested dataset version could not be found.",
            )
        self.assert_in_sandbox(snap.parquet_uri)
        local_path = snap.parquet_uri.removeprefix("file://")
        if not os.path.exists(local_path):
            raise SlateAnalyticsError(
                code=ErrorCode.DATASET_UNAVAILABLE,
                message=f"Parquet file missing at '{local_path}'",
                user_message="The dataset storage file is currently unavailable.",
            )
        return snap
