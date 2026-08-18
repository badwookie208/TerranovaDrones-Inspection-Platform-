from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from app.core.object_urls import OptionalSignedObjectUrl
from app.core.object_urls import SignedJsonDict


class InspectionBase(BaseModel):
    inspection_date: datetime
    status: str = "draft"
    # routine | post_commissioning (see models.InspectionType). Validated
    # service-side via _inspection_type_from_str, mirroring status.
    inspection_type: str = "routine"
    pilot_name: str | None = Field(None, max_length=255)
    drone_model: str | None = Field(None, max_length=255)
    thermal_sensor: str | None = Field(None, max_length=255)
    rgb_sensor: str | None = Field(None, max_length=255)
    flight_altitude_m: float | None = None
    gsd_cm: float | None = None
    ambient_temp_c: float | None = None
    irradiance_w_m2: float | None = None
    wind_speed_ms: float | None = None
    sky_conditions: str | None = Field(None, max_length=255)
    capture_start: datetime | None = None
    capture_end: datetime | None = None


class InspectionCreate(InspectionBase):
    site_id: UUID


class InspectionResolveRequest(BaseModel):
    """ADR-0033 PR-4b: the edge->cloud "resolve or create" handshake.

    `external_ref` is the edge's own stable idempotency key for the
    mission (`site.toml [detect].mission_id`) — combined with `site_id`
    it's the DB-enforced create-or-get key (`uq_inspections_site_external_ref`).
    The remaining fields are best-effort inspection metadata; a repeat call
    for the same (site_id, external_ref) returns the ALREADY-created row
    unchanged — this endpoint never updates an existing inspection's
    metadata, it only creates-or-returns the id.
    """

    site_id: UUID
    external_ref: str = Field(..., min_length=1, max_length=255)
    inspection_date: datetime | None = None
    inspection_type: str = "routine"
    pilot_name: str | None = Field(None, max_length=255)
    drone_model: str | None = Field(None, max_length=255)
    thermal_sensor: str | None = Field(None, max_length=255)


class InspectionResolveResult(BaseModel):
    id: UUID
    created: bool


class AcceptanceRead(BaseModel):
    """IEC 62446-1 acceptance grade for a (post-commissioning) inspection."""

    grade: str  # pass | conditional | fail
    total_defects: int
    critical_defects: int
    defect_density_per_mw: float | None
    reasons: list[str]


class InspectionUpdate(BaseModel):
    inspection_date: datetime | None = None
    status: str | None = None
    inspection_type: str | None = None
    pilot_name: str | None = Field(None, max_length=255)
    drone_model: str | None = Field(None, max_length=255)
    thermal_sensor: str | None = Field(None, max_length=255)
    rgb_sensor: str | None = Field(None, max_length=255)
    flight_altitude_m: float | None = None
    gsd_cm: float | None = None
    ambient_temp_c: float | None = None
    irradiance_w_m2: float | None = None
    wind_speed_ms: float | None = None
    sky_conditions: str | None = Field(None, max_length=255)
    capture_start: datetime | None = None
    capture_end: datetime | None = None
    orthomosaic_thermal_url: str | None = None
    orthomosaic_rgb_url: str | None = None
    raw_imagery_url: str | None = None


class InspectionRead(InspectionBase):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    site_id: UUID
    # Signed on the READ schema only. InspectionBase carries the same three
    # fields and is inherited by InspectionCreate/InspectionUpdate, where a
    # signed, expiring URL would be written straight into the database.
    orthomosaic_thermal_url: OptionalSignedObjectUrl
    orthomosaic_rgb_url: OptionalSignedObjectUrl
    raw_imagery_url: OptionalSignedObjectUrl
    processing_log: SignedJsonDict
    created_at: datetime
    updated_at: datetime
    # Optional counts populated by `list_for_org` for list views (defect /
    # report panels per inspection). None on `get` for performance — call the
    # /defects and /reports endpoints directly for full data.
    defect_count: int | None = None
    critical_defect_count: int | None = None
    report_count: int | None = None
