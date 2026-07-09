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
    created_at: datetime
    updated_at: datetime


class UserMove(BaseModel):
    """Assign a user to another org node in the caller's tree (org-hierarchy PR 4b)."""
    organization_id: UUID
