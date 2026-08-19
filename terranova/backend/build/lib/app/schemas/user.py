from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr

# Roles a customer admin may assign within their own org (never
# is_platform_staff — that's DB/seed-only).
AssignableRole = Literal["admin", "analyst", "viewer", "field_tech"]


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    email: str
    full_name: str | None
    role: str
    # Soft-deactivation flag — an inactive member can't sign in but is kept for
    # history + can be reactivated.
    is_active: bool = True
    # Read-only Terranova-staff flag — lets the frontend hide staff-only
    # surfaces (e.g. the cross-org /admin/quotes nav) from customer users.
    # Only settable via the DB / seed script (never a request body), so
    # exposing it read-only carries no escalation risk.
    is_platform_staff: bool = False
    # Per-user notification preference — whether Terranova emails this user the
    # weekly digest. Settable by the user on their own row via
    # PATCH /users/me (see UserPreferencesUpdate).
    weekly_digest_opt_in: bool = True
    created_at: datetime
    updated_at: datetime


class UserPreferencesUpdate(BaseModel):
    """Self-service notification preferences a user may set on their own row
    (PATCH /users/me). Only the fields present are updated."""
    weekly_digest_opt_in: bool | None = None


class UserInvite(BaseModel):
    """Invite a teammate into the caller's own org (admin self-service)."""
    email: EmailStr
    full_name: str | None = None
    role: AssignableRole = "viewer"


class UserManageUpdate(BaseModel):
    """Admin changes to a teammate's role and/or active status. Only present
    fields are applied."""
    role: AssignableRole | None = None
    is_active: bool | None = None


class UserInviteResponse(BaseModel):
    user: UserRead
    invited: bool
    invite_error: str | None = None


class UserMove(BaseModel):
    """Assign a user to another org node in the caller's tree (org-hierarchy PR 4b)."""
    organization_id: UUID
