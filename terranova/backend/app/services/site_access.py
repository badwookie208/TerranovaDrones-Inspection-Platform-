"""Per-site access for field_tech users (mobile app Phase 0).

`visible_site_ids` is the shared enforcement helper: for a field_tech it returns
the set of site ids they're assigned to (possibly empty); for every other role
it returns None, meaning "no per-site restriction" (org-wide, unchanged). Read
services take an optional `visible_sites` filter and apply it only when non-None.

Also holds the admin-gated technician↔site assignment CRUD.
See docs/scoping/mobile-app-phase0-access-sync-2026-07-02.md.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Site, User, UserSiteAssignment

FIELD_TECH_ROLE = "field_tech"


def ensure_site_visible(visible: set[UUID] | None, site_id: UUID) -> None:
    """Raise 404 when a field_tech's `visible` set excludes `site_id`. No-op
    when `visible` is None (org-wide roles). Use for site-keyed read endpoints."""
    if visible is not None and site_id not in visible:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")


async def visible_site_ids(session: AsyncSession, user) -> set[UUID] | None:
    """Site ids the user may read. None ⇒ no per-site restriction (admin /
    analyst / viewer). A set (possibly empty) ⇒ a field_tech's assigned sites."""
    if user.role != FIELD_TECH_ROLE:
        return None
    rows = await session.execute(
        select(UserSiteAssignment.site_id).where(
            UserSiteAssignment.user_id == user.id
        )
    )
    return set(rows.scalars().all())


async def _verify_site_in_org(
    session: AsyncSession, org_id: UUID, site_id: UUID
) -> None:
    ok = (
        await session.execute(
            select(Site.id).where(Site.id == site_id, Site.organization_id == org_id)
        )
    ).scalar_one_or_none()
    if ok is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Site not found")


async def _verify_user_in_org(
    session: AsyncSession, org_id: UUID, user_id: UUID
) -> None:
    ok = (
        await session.execute(
            select(User.id).where(User.id == user_id, User.organization_id == org_id)
        )
    ).scalar_one_or_none()
    if ok is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")


async def list_technicians(
    session: AsyncSession, org_id: UUID, site_id: UUID
) -> list[User]:
    await _verify_site_in_org(session, org_id, site_id)
    rows = await session.execute(
        select(User)
        .join(UserSiteAssignment, UserSiteAssignment.user_id == User.id)
        .where(
            UserSiteAssignment.site_id == site_id,
            User.organization_id == org_id,
        )
        .order_by(User.full_name)
    )
    return list(rows.scalars().all())


async def assign(
    session: AsyncSession, org_id: UUID, site_id: UUID, user_id: UUID
) -> None:
    """Assign a user to a site (idempotent). Both must be in the caller's org."""
    await _verify_site_in_org(session, org_id, site_id)
    await _verify_user_in_org(session, org_id, user_id)
    existing = (
        await session.execute(
            select(UserSiteAssignment.id).where(
                UserSiteAssignment.user_id == user_id,
                UserSiteAssignment.site_id == site_id,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(UserSiteAssignment(user_id=user_id, site_id=site_id))
        await session.commit()


async def unassign(
    session: AsyncSession, org_id: UUID, site_id: UUID, user_id: UUID
) -> None:
    await _verify_site_in_org(session, org_id, site_id)
    await session.execute(
        delete(UserSiteAssignment).where(
            UserSiteAssignment.user_id == user_id,
            UserSiteAssignment.site_id == site_id,
        )
    )
    await session.commit()
