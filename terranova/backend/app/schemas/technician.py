from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class TechnicianRead(BaseModel):
    """A user assigned to a site (mobile-app field access)."""
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: str
    full_name: str | None
    role: str


class TechnicianAssign(BaseModel):
    user_id: UUID
