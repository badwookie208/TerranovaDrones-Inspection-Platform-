from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AssetBase(BaseModel):
    parent_id: UUID | None = None
    external_id: str | None = Field(None, max_length=255)
    asset_type: str
    name: str | None = Field(None, max_length=255)
    metadata: dict = Field(default_factory=dict)


class AssetCreate(AssetBase):
    site_id: UUID


class AssetUpdate(BaseModel):
    parent_id: UUID | None = None
    external_id: str | None = Field(None, max_length=255)
    asset_type: str | None = None
    name: str | None = Field(None, max_length=255)
    metadata: dict | None = None


class AssetRead(AssetBase):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    site_id: UUID
    created_at: datetime
    updated_at: datetime
