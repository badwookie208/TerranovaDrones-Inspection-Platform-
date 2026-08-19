"""Lead intake schemas — free-first-flight funnel (Move #2 PR β).

POST shape (`LeadCreate`) is public + permissive: lightweight field
validation only; we accept anything that round-trips so the founder
can review marginal leads instead of having them filtered out by the
API. GET shape (`LeadRead`) is admin-only.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


Vertical = Literal["solar", "substation", "both"]


class LeadCreate(BaseModel):
    name: str = Field(min_length=1, max_length=256)
    email: EmailStr
    vertical: Vertical
    capacity_mw: float | None = Field(default=None, ge=0)
    location: str = Field(min_length=1, max_length=256)
    description: str = Field(min_length=1, max_length=4096)
    # `source` defaults to "pricing_page" at the DB layer so callers
    # don't normally need to send it; future surfaces (referral, blog,
    # partner page) can override.
    source: str | None = Field(default=None, max_length=64)


class LeadRead(BaseModel):
    id: int
    created_at: datetime
    name: str
    email: str
    vertical: str
    capacity_mw: float | None
    location: str
    description: str
    status: str
    source: str
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    reviewer_note: str | None

    model_config = {"from_attributes": True}


LeadStatus = Literal["new", "contacted", "qualified", "converted", "declined"]


class LeadUpdate(BaseModel):
    """Staff triage of a lead. Both fields optional so a caller can set the
    status, add a note, or both. An empty patch is a no-op."""

    status: LeadStatus | None = None
    reviewer_note: str | None = Field(default=None, max_length=4096)


class LeadList(BaseModel):
    items: list[LeadRead]
    total: int


class LeadCreateResponse(BaseModel):
    """Minimal response to the public POST — does NOT echo the row back.

    We intentionally don't leak the lead ID to the public client so a
    submitter can't enumerate other leads by guessing IDs.
    """
    ok: bool = True
