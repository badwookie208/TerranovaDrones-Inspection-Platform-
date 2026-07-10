from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    email: str
    full_name: str | None
    role: str
    # Read-only Terranova-staff flag — lets the frontend hide staff-only
    # surfaces (e.g. the cross-org /admin/quotes nav) from customer users.
    # Only settable via the DB / seed script (never a request body), so
    # exposing it read-only carries no escalation risk.
    is_platform_staff: bool = False
    created_at: datetime
    updated_at: datetime


class UserMove(BaseModel):
    """Assign a user to another org node in the caller's tree (org-hierarchy PR 4b)."""
    organization_id: UUID
