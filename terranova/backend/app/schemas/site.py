from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import GeoPoint


class SiteBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    vertical: str = "solar"
    location_text: str | None = Field(None, max_length=512)
    centroid: GeoPoint | None = None
    capacity_mw: float | None = Field(None, ge=0)
    commissioned_date: datetime | None = None
    module_count: int | None = Field(None, ge=0)
    module_wp: int | None = Field(None, ge=0)
    settings: dict = Field(default_factory=dict)


class SiteCreate(SiteBase):
    pass


class SiteUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    vertical: str | None = None
    location_text: str | None = Field(None, max_length=512)
    centroid: GeoPoint | None = None
    capacity_mw: float | None = Field(None, ge=0)
    commissioned_date: datetime | None = None
    module_count: int | None = Field(None, ge=0)
    module_wp: int | None = Field(None, ge=0)
    settings: dict | None = None


class SiteRead(SiteBase):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    created_at: datetime
    updated_at: datetime
