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
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.models import User, UserRole
from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user, require_role
from app.schemas.user import (
    UserInvite,
    UserInviteResponse,
    UserManageUpdate,
    UserMove,
    UserPreferencesUpdate,
    UserRead,
)
from app.services import org_access
from app.services.clerk_admin import ClerkInviteError, send_customer_invitation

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


@router.post(
    "/invite",
    response_model=UserInviteResponse,
    status_code=status.HTTP_201_CREATED,
)
async def invite_user(
    payload: UserInvite,
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UserInviteResponse:
    """Invite a teammate into the caller's OWN org (admin self-service).

    Creates a pending user (clerk_user_id NULL — linked on first verified
    sign-in) with the chosen role, then best-effort sends a Clerk invitation.
    409 if the email already belongs to a user. Tenancy lives in our DB, so the
    row is the source of truth; a failed Clerk invite still creates the member
    and reports `invited=False` so the admin can resend."""
    email = str(payload.email).strip().lower()
    if (
        await session.execute(select(User.id).where(User.email == email))
    ).scalar_one_or_none() is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"a user with email '{email}' already exists",
        )
    new_user = User(
        organization_id=user.organization_id,
        clerk_user_id=None,
        email=email,
        full_name=payload.full_name,
        role=UserRole(payload.role),
        is_platform_staff=False,
    )
    session.add(new_user)
    await session.commit()
    await session.refresh(new_user)

    invited = False
    invite_error: str | None = None
    try:
        invited = await send_customer_invitation(email, settings)
    except ClerkInviteError as e:
        invite_error = str(e)

    return UserInviteResponse(
        user=UserRead.model_validate(new_user),
        invited=invited,
        invite_error=invite_error,
    )


@router.patch("/{user_id}", response_model=UserRead)
async def manage_user(
    user_id: UUID,
    payload: UserManageUpdate,
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> UserRead:
    """Change a teammate's role and/or active status. Admin, caller's OWN org
    only (404 for another tenant's user). Cannot manage platform staff, and
    cannot demote or deactivate the LAST active admin (org-lockout guard)."""
    row = (
        await session.execute(
            select(User).where(
                User.id == user_id,
                User.organization_id == user.organization_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if row.is_platform_staff:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Cannot manage platform staff"
        )

    new_role = UserRole(payload.role) if payload.role is not None else row.role
    new_active = (
        payload.is_active if payload.is_active is not None else row.is_active
    )

    # Org-lockout guard: block a change that would leave the org with no active
    # admin (demoting or deactivating the current sole active admin).
    removes_admin = row.role == UserRole.ADMIN and row.is_active and (
        new_role != UserRole.ADMIN or not new_active
    )
    if removes_admin:
        active_admins = (
            await session.execute(
                select(func.count(User.id)).where(
                    User.organization_id == user.organization_id,
                    User.role == UserRole.ADMIN,
                    User.is_active.is_(True),
                )
            )
        ).scalar_one()
        if active_admins <= 1:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Cannot remove the organization's last active admin",
            )

    row.role = new_role
    row.is_active = new_active
    await session.commit()
    await session.refresh(row)
    return UserRead.model_validate(row)
