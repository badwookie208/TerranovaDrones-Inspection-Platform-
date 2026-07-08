"""Schemas for the managed-flight dispatch request (Move #4 PR α.2).

A request is org-scoped: a customer asks for a specific platform pilot (chosen
from ``GET /pilots/available``) to fly a given inspection.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ManagedFlightRequestCreate(BaseModel):
    pilot_id: UUID
    notes: str | None = Field(None, max_length=2000)


class ManagedFlightRequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    inspection_id: UUID
    pilot_id: UUID
    requested_by_user_id: UUID | None
    status: str
    notes: str | None
    created_at: datetime
    updated_at: datetime


class PilotSummary(BaseModel):
    """Customer-visible pilot fields (D6: named pilot + credentials)."""
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    credential_level: str
    certifications: list[str]
    accepts_substation: bool


class ManagedFlightRequestDetail(BaseModel):
    """The managed-flight request on an inspection, with the pilot embedded —
    what the customer sees on the inspection detail page (PR γ)."""
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    inspection_id: UUID
    status: str
    notes: str | None
    created_at: datetime
    pilot: PilotSummary
