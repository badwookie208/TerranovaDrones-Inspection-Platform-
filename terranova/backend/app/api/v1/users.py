"""Current-user endpoint for role-aware UI gating.

Exposes the authenticated user (id, organization_id, email, role) so the
frontend can hide admin-only surfaces from viewers rather than letting
them click a nav entry and hit a 403 panel.

Org-scoping is implicit — the endpoint returns only the caller's own
user row, which is loaded by `get_current_user` from the bearer token.
"""
from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User, UserRole
from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user, require_role
from app.schemas.user import UserMove, UserPreferencesUpdate, UserRead
from app.services import org_access

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserRead])
async def list_users(
    role: str | None = Query(
        None, description="Filter by role, e.g. field_tech (for site assignment)."
    ),
    scope: Literal["own", "subtree"] = Query(
        "own",
        description=(
            "'own' (default) returns only the caller's own org — used by the "
            "site-technicians picker. 'subtree' returns the caller's full "
            "accessible tree (own org + direct sub-orgs) — used by the "
            "assign-to-sub-org move picker so a user already in a sub-org "
            "stays selectable. Always bounded by accessible_org_ids."
        ),
    ),
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> list[UserRead]:
    """List users the caller may pick from. Admin-gated. Scoped to the
    caller's own org by default, or the full accessible subtree when
    ``scope=subtree`` (still bounded by ``accessible_org_ids`` — never wider
    than the caller's own descendants)."""
    if scope == "subtree":
        org_ids = await org_access.accessible_org_ids(session, user)
    else:
        org_ids = {user.organization_id}
    stmt = select(User).where(User.organization_id.in_(org_ids))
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


@router.post("/{user_id}/move", response_model=UserRead)
async def move_user(
    user_id: UUID,
    payload: UserMove,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> UserRead:
    """Assign a user to another org (sub-org node) within the caller's
    accessible tree — e.g. moving a technician down into the Permian
    sub-org. Terranova staff (any org) or an admin (their own subtree).
    Both the user's current org and the target must be accessible: 404 if
    the user isn't, 422 if the target org isn't, 403 for non-admins."""
    if not (user.is_platform_staff or user.role == "admin"):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Requires platform staff or an org admin",
        )
    accessible = await org_access.accessible_org_ids(session, user)
    row = (
        await session.execute(
            select(User).where(
                User.id == user_id, User.organization_id.in_(accessible)
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if payload.organization_id not in accessible:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Target organization not found"
        )
    row.organization_id = payload.organization_id
    await session.commit()
    await session.refresh(row)
    return UserRead.model_validate(row)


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


@router.patch("/me", response_model=UserRead)
async def update_me(
    payload: UserPreferencesUpdate,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> UserRead:
    """Update the caller's own notification preferences. Self-scoped — only the
    caller's row is loaded and mutated, so there is no cross-tenant surface.
    Only fields present in the body are applied."""
    row = (
        await session.execute(select(User).where(User.id == user.id))
    ).scalar_one()
    if payload.weekly_digest_opt_in is not None:
        row.weekly_digest_opt_in = payload.weekly_digest_opt_in
    await session.commit()
    await session.refresh(row)
    return UserRead.model_validate(row)
