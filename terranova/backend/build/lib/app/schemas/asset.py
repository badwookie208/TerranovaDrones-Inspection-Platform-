from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from app.core.object_urls import SignedJsonDict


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
    # Redeclared from the Base purely to attach signing to the READ path.
    # The Base is also inherited by the Create/Update REQUEST bodies, where
    # signing would persist an expiring URL into the database.
    metadata: SignedJsonDict = Field(default_factory=dict)
    id: UUID
    site_id: UUID
    created_at: datetime
    updated_at: datetime
