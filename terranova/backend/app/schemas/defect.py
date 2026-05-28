from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import GeoPoint


class AssetCrumb(BaseModel):
    """One link in the asset hierarchy chain (deepest first by default)."""
    id: UUID
    asset_type: str
    name: str | None
    external_id: str | None


class AssetPath(BaseModel):
    """Asset hierarchy from a defect's mapped asset up to the site root.

    `crumbs` is ordered root-first (Inverter → Combiner → String → Module).
    Empty if the defect is unmapped (asset_id is NULL).
    """
    defect_id: UUID
    crumbs: list[AssetCrumb]


class DefectBase(BaseModel):
    asset_id: UUID | None = None
    defect_type_id: UUID
    severity: int = Field(..., ge=1, le=5)
    status: str = "new"
    location: GeoPoint | None = None
    delta_temp_c: float | None = None
    affected_module_count: int = Field(1, ge=1)
    thermal_image_url: str | None = None
    rgb_image_url: str | None = None
    estimated_power_loss_kw: float | None = None
    estimated_annual_loss_usd: float | None = None
    confidence: float | None = Field(None, ge=0, le=1)
    recommended_action: str | None = None
    notes: str | None = None


class DefectCreate(DefectBase):
    inspection_id: UUID


class DefectUpdate(BaseModel):
    asset_id: UUID | None = None
    severity: int | None = Field(None, ge=1, le=5)
    status: str | None = None
    notes: str | None = None
    recommended_action: str | None = None


class DefectRead(DefectBase):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    inspection_id: UUID
    correlation_notes: list
    acknowledged_at: datetime | None
    acknowledged_by: UUID | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime
