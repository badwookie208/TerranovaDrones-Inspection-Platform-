"""Schemas for the managed-flight pilot marketplace (competitive Move #4).

Pilots are platform-scoped (no ``organization_id``): they are matched to a
customer's site by service radius, not owned by an org.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import GeoPoint

#: D2 vetting bar — the allowed credential levels, cheapest funnel → narrowest.
CREDENTIAL_LEVELS: frozenset[str] = frozenset(
    {"part107_insured", "part107_ir_insured", "ir_l2_expert"}
)
PILOT_STATUSES: frozenset[str] = frozenset({"active", "inactive", "pending"})


class PilotBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    email: str = Field(..., min_length=3, max_length=255)
    credential_level: str = Field("part107_ir_insured", max_length=32)
    certifications: list[str] = Field(default_factory=list)
    home_location: GeoPoint | None = None
    service_radius_km: float = Field(160.0, gt=0, le=5000)
    accepts_substation: bool = False
    pilot_fee_usd: Decimal | None = Field(None, ge=0)
    platform_markup_pct: Decimal | None = Field(None, ge=0, le=100)
    status: str = Field("active", max_length=16)


class PilotCreate(PilotBase):
    pass


class PilotRead(PilotBase):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    created_at: datetime
    updated_at: datetime


class AvailablePilot(BaseModel):
    """A pilot matched to a site by service radius, with computed distance.

    Returned nearest-first by ``GET /pilots/available``; this is the payload
    the operator GUI's pilot-picker (PR β) renders. Carries only the
    customer-visible fields per D6 (name + credentials), plus distance.
    """
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    credential_level: str
    certifications: list[str]
    accepts_substation: bool
    service_radius_km: float
    distance_km: float
