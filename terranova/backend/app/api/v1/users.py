"""Current-user endpoint for role-aware UI gating.

Exposes the authenticated user (id, organization_id, email, role) so the
frontend can hide admin-only surfaces from viewers rather than letting
them click a nav entry and hit a 403 panel.

Org-scoping is implicit — the endpoint returns only the caller's own
user row, which is loaded by `get_current_user` from the bearer token.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User, UserRole
from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user, require_role
from app.schemas.user import UserRead

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserRead])
async def list_users(
    role: str | None = Query(
        None, description="Filter by role, e.g. field_tech (for site assignment)."
    ),
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> list[UserRead]:
    """List the caller's org users. Admin-gated (used by the site-technicians
    assignment UI to pick a field_tech). Org-scoped."""
    stmt = select(User).where(User.organization_id == user.organization_id)
    if role is not None:
        try:
            stmt = stmt.where(User.role == UserRole(role))
        except ValueError as e:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, f"Invalid role: {role}"
            ) from e
    stmt = stmt.order_by(User.full_name)
    rows = (await session.execute(stmt)).scalars().all()
    return [UserRead.model_validate(u) for u in rows]


@router.get("/me", response_model=UserRead)
async def get_me(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> UserRead:
    """Return the current authenticated user.

    `CurrentUser` (from the auth dep) carries id/org/email/role but not
    timestamps; re-load the row to satisfy the full `UserRead` shape.
    """
    result = await session.execute(select(User).where(User.id == user.id))
    row = result.scalar_one()
    return UserRead.model_validate(row)
