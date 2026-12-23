from __future__ import annotations

from pydantic import BaseModel, Field
from slate_analytics.models.types import LogicalType, RelationSchema


class ColumnCatalogEntry(BaseModel):
    name: str = Field(..., min_length=1)
    logical_type: LogicalType


class DatasetCatalogSnapshot(BaseModel):
    dataset_id: str = Field(..., min_length=1)
    dataset_version_id: str = Field(..., min_length=1)
    parquet_uri: str = Field(..., min_length=1)
    ingest_checksum: str = Field(..., min_length=1)
    columns: list[ColumnCatalogEntry] = Field(default_factory=list)

    def to_relation_schema(self) -> RelationSchema:
        from slate_analytics.models.types import ColumnSchema

        return RelationSchema(
            columns=[ColumnSchema(name=c.name, logical_type=c.logical_type) for c in self.columns]
        )
