from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from app.core.object_urls import SignedJsonDict


class OrganizationBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    logo_url: str | None = None
    settings: dict = Field(default_factory=dict)


class OrganizationCreate(OrganizationBase):
    slug: str = Field(..., min_length=1, max_length=255, pattern=r"^[a-z0-9-]+$")


class SubOrgCreate(OrganizationBase):
    """Create a sub-org under a parent (customer-org-hierarchy PR 4). The
    parent id comes from the path; depth/cycle rules are enforced server-side."""
    slug: str = Field(..., min_length=1, max_length=255, pattern=r"^[a-z0-9-]+$")


class OrganizationUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    logo_url: str | None = None
    settings: dict | None = None


class OrganizationRead(OrganizationBase):
    model_config = ConfigDict(from_attributes=True)
    # Redeclared from the Base purely to attach signing to the READ path.
    # The Base is also inherited by the Create/Update REQUEST bodies, where
    # signing would persist an expiring URL into the database.
    settings: SignedJsonDict = Field(default_factory=dict)
    id: UUID
    slug: str
    parent_org_id: UUID | None = None
    created_at: datetime
    updated_at: datetime
