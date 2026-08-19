"""Schemas for the pilot self-service portal (Move #4 PR δ.1).

These are the pilot-facing views — a pilot authenticates via
``get_current_pilot`` and sees their own profile plus the dispatch queue of
managed-flight requests targeting them. Unlike the customer-facing
``ManagedFlightRequestDetail`` (which embeds the pilot), these embed the
*site / inspection / customer* context the pilot needs to plan the flight.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class PilotMe(BaseModel):
    """The authenticated pilot's own profile."""
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    email: str
    credential_level: str
    certifications: list[str]
    accepts_substation: bool
    status: str


class PilotRequestRead(BaseModel):
    """A managed-flight request as the assigned pilot sees it — with the
    customer / site / inspection context needed to plan the flight."""
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    status: str
    notes: str | None
    created_at: datetime
    inspection_id: UUID
    inspection_date: datetime
    site_name: str
    site_location_text: str | None
    customer_org_name: str
