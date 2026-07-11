"""In-app customer onboarding schemas (customer-onboarding-2026-07-11.md PR 3)."""
from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

from app.schemas.organization import OrganizationRead


class OnboardCustomerRequest(BaseModel):
    org_name: str = Field(min_length=1, max_length=255)
    slug: str = Field(min_length=1, max_length=255, pattern=r"^[a-z0-9-]+$")
    primary_email: EmailStr
    primary_name: str | None = Field(default=None, max_length=255)
    # Optional: the lead this customer came from — marked 'converted' on success.
    lead_id: int | None = Field(default=None, ge=1)


class OnboardCustomerResponse(BaseModel):
    organization: OrganizationRead
    primary_user_id: UUID
    primary_user_email: str
    # Whether the Clerk invitation email was actually sent. False when no Clerk
    # secret is configured (dev/CI) OR the invite call failed — in the latter
    # case the org + pending user still exist and the invite can be resent.
    invited: bool
    invite_error: str | None = None
