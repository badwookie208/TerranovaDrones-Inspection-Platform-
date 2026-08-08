"""Mobile offline sync — one site's delta since a cursor.

Returns the site + its inspections + defects whose `updated_at >= since`
(everything on an initial sync), plus a new cursor (the max updated_at seen).
`>=` + client-side de-dup handles same-timestamp ties (D-c). Org-scoped and, for
a field_tech, restricted to assigned sites (reuses visible_site_ids).
See docs/scoping/mobile-app-phase0-access-sync-2026-07-02.md.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Defect, DefectDeletion, Inspection, Site
from app.schemas.field_sync import FieldSyncResponse
from app.services import defect_service, inspection_service, site_service
from app.services.defect_service import classified_visibility_clause


async def build_sync(
    session: AsyncSession,
    *,
    org_id: UUID,
    site_id: UUID,
    since: datetime | None,
    visible_sites: set[UUID] | None,
    user_role: str | None = None,
) -> FieldSyncResponse:
    site = (
        await session.execute(
            select(Site).where(Site.id == site_id, Site.organization_id == org_id)
        )
    ).scalar_one_or_none()
    if site is None or (visible_sites is not None and site_id not in visible_sites):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Site not found")

    insp_stmt = select(Inspection).where(Inspection.site_id == site_id)
    if since is not None:
        insp_stmt = insp_stmt.where(Inspection.updated_at >= since)
    inspections = list((await session.execute(insp_stmt)).scalars().all())

    def_stmt = (
        select(Defect)
        .join(Inspection, Defect.inspection_id == Inspection.id)
        .where(Inspection.site_id == site_id)
        # Customer-visibility gate (PR 5): the field tech is a customer user;
        # staff-hidden defects must not sync to the device.
        .where(Defect.visible_to_customer.is_(True))
    )
    # NERC CIP gate: the same predicate `/defects` uses. Without it this
    # surface returned BCSI/CEII defects — with GPS coordinates — to the
    # exact roles the gate exists to exclude.
    cip = classified_visibility_clause(user_role, site.vertical)
    if cip is not None:
        def_stmt = def_stmt.where(cip)
    if since is not None:
        def_stmt = def_stmt.where(Defect.updated_at >= since)
    defects = list((await session.execute(def_stmt)).scalars().all())

    # Tombstones: defects deleted since the cursor, so the client prunes them.
    del_stmt = select(DefectDeletion).where(DefectDeletion.site_id == site_id)
    if since is not None:
        del_stmt = del_stmt.where(DefectDeletion.deleted_at >= since)
    deletions = list((await session.execute(del_stmt)).scalars().all())

    # New high-watermark: latest change across the site + returned rows +
    # deletions (the site is always present, so this is never empty).
    stamps = (
        [site.updated_at]
        + [i.updated_at for i in inspections]
        + [d.updated_at for d in defects]
        + [x.deleted_at for x in deletions]
    )
    cursor = max(stamps)

    return FieldSyncResponse(
        cursor=cursor,
        site=site_service._to_read(site),
        inspections=[inspection_service._to_read(i) for i in inspections],
        defects=[defect_service._to_read(d) for d in defects],
        deleted_ids=[x.defect_id for x in deletions],
    )
