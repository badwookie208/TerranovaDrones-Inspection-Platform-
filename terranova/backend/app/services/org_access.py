"""Org-hierarchy read scope — parent / sub-org tenancy.

`accessible_org_ids` is the shared read-scope helper (the org-level sibling
of `app/services/site_access.py::visible_site_ids`): the set of org ids a
user may read = their own org plus its direct sub-orgs. Sibling sub-orgs
stay isolated from each other; a sub-org user sees only their own org.

PR 1 wires the helper + validation only — no endpoint consumes it yet
(subtree enforcement on reads is PR 2). The platform-staff bypass
(staff -> ALL orgs) lands in PR 3; until then every user is scoped to
their own subtree.

Depth is capped at 2 (parent -> sub-org): `ensure_valid_parent` rejects
deeper nesting on write, which keeps `accessible_org_ids` a single-hop
children query rather than a recursive walk.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Organization

# parent -> sub-org. Deeper nesting is rejected on write (memo Q2).
MAX_HIERARCHY_DEPTH = 2


async def child_org_ids(session: AsyncSession, parent_org_id: UUID) -> set[UUID]:
    """The direct sub-org ids of `parent_org_id` (empty set for a leaf)."""
    rows = await session.execute(
        select(Organization.id).where(
            Organization.parent_org_id == parent_org_id
        )
    )
    return set(rows.scalars().all())


async def accessible_org_ids(session: AsyncSession, user) -> set[UUID]:
    """Org ids `user` may read.

    - Terranova platform staff read across ALL orgs (the cross-org oversight
      role) — every org id.
    - A standalone/leaf or sub-org user gets just their own org (siblings
      excluded — that's the isolation guarantee).
    - A parent-org user additionally sees every direct child.

    Never empty (a non-staff user always contains at least their own org).
    """
    if getattr(user, "is_platform_staff", False):
        rows = await session.execute(select(Organization.id))
        return set(rows.scalars().all())
    ids = {user.organization_id}
    ids |= await child_org_ids(session, user.organization_id)
    return ids


async def ensure_valid_parent(
    session: AsyncSession,
    *,
    parent_org_id: UUID | None,
    org_id: UUID | None = None,
) -> None:
    """Validate a proposed `parent_org_id` before assigning it to an org.

    Raises HTTPException on any violation; a no-op when `parent_org_id` is
    None (making/keeping a top-level org). `org_id` is the org being
    (re)parented — pass None when creating a brand-new sub-org.

    Rules (depth <= 2, no cycles):
    - an org cannot be its own parent (400);
    - the parent must exist (404);
    - the parent must itself be top-level — no grandparents (409); and
    - the org being parented must have no sub-orgs of its own, else it
      would become a depth-3 middle node (409).
    """
    if parent_org_id is None:
        return
    if org_id is not None and parent_org_id == org_id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "An organization cannot be its own parent",
        )
    parent = (
        await session.execute(
            select(Organization).where(Organization.id == parent_org_id)
        )
    ).scalar_one_or_none()
    if parent is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "Parent organization not found"
        )
    if parent.parent_org_id is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Parent organization is already a sub-org (max hierarchy depth is 2)",
        )
    if org_id is not None and await child_org_ids(session, org_id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Organization has sub-orgs and cannot itself become a sub-org",
        )
