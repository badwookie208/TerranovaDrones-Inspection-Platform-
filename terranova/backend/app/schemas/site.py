from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import GeoPoint
from app.core.object_urls import SignedJsonDict


class SiteBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    vertical: str = "solar"
    location_text: str | None = Field(None, max_length=512)
    centroid: GeoPoint | None = None
    capacity_mw: float | None = Field(None, ge=0)
    commissioned_date: datetime | None = None
    module_count: int | None = Field(None, ge=0)
    module_wp: int | None = Field(None, ge=0)
    # Substation-only field; 4-value enum per IEEE 1247 + NERC CIP-011-3.
    # Required for substation sites at the service layer; rejected on
    # non-substation sites. Mirrors operator-side site.toml
    # [substation].nerc_cip_classification.
    nerc_cip_classification: str | None = None
    settings: dict = Field(default_factory=dict)
    # EPC/contractor that built this site (must belong to the caller's org).
    contractor_id: UUID | None = None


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
    nerc_cip_classification: str | None = None
    settings: dict | None = None
    contractor_id: UUID | None = None


class SiteMove(BaseModel):
    """Move a site to another org in the caller's tree (org-hierarchy PR 4)."""
    organization_id: UUID


class SiteRead(SiteBase):
    model_config = ConfigDict(from_attributes=True)
    # Redeclared from the Base purely to attach signing to the READ path.
    # The Base is also inherited by the Create/Update REQUEST bodies, where
    # signing would persist an expiring URL into the database.
    settings: SignedJsonDict = Field(default_factory=dict)
    id: UUID
    organization_id: UUID
    created_at: datetime
    updated_at: datetime
