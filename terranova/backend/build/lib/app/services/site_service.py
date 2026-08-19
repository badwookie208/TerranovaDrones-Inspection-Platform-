"""Site CRUD, scoped to the caller's organization."""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Contractor, NercCipClassification, Site, VerticalType
from app.schemas.site import SiteCreate, SiteRead, SiteUpdate
from app.services._geo import geopoint_to_ewkt, wkb_to_geopoint


async def _validate_contractor_in_org(
    session: AsyncSession, org_id: UUID, contractor_id: UUID | None,
) -> None:
    """A site's contractor must belong to the same org — the FK alone would
    accept another org's contractor id (a cross-tenant leak)."""
    if contractor_id is None:
        return
    exists = (
        await session.execute(
            select(Contractor.id).where(
                Contractor.id == contractor_id,
                Contractor.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if exists is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Contractor not found"
        )


def _vertical_from_str(v: str) -> VerticalType:
    try:
        return VerticalType(v)
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid vertical: {v}",
        ) from e


def _nerc_cip_from_str(v: str) -> NercCipClassification:
    try:
        return NercCipClassification(v)
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid nerc_cip_classification: {v} "
            f"(must be one of BCSI / CEII / public / unknown)",
        ) from e


def _validate_nerc_cip_field(
    vertical: VerticalType, nerc_cip: str | None,
) -> NercCipClassification | None:
    """`nerc_cip_classification` only applies to substation sites.

    - Substation site + value supplied → coerce + return enum.
    - Substation site + value None → return None (operator left it
      unset; the operator-side publishability gate handles unknown).
    - Non-substation site + value supplied → 422 (don't silently
      ignore — surface the misuse so the caller can fix the payload).
    - Non-substation site + value None → return None (default).
    """
    if nerc_cip is None:
        return None
    if vertical != VerticalType.SUBSTATION:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"nerc_cip_classification is only valid on substation sites "
            f"(this site is {vertical.value})",
        )
    return _nerc_cip_from_str(nerc_cip)


def _to_read(site: Site) -> SiteRead:
    return SiteRead(
        id=site.id,
        organization_id=site.organization_id,
        name=site.name,
        vertical=site.vertical.value if hasattr(site.vertical, "value") else site.vertical,
        location_text=site.location_text,
        centroid=wkb_to_geopoint(site.centroid),
        capacity_mw=site.capacity_mw,
        commissioned_date=site.commissioned_date,
        module_count=site.module_count,
        module_wp=site.module_wp,
        nerc_cip_classification=(
            site.nerc_cip_classification.value
            if site.nerc_cip_classification is not None
            else None
        ),
        settings=site.settings or {},
        contractor_id=site.contractor_id,
        created_at=site.created_at,
        updated_at=site.updated_at,
    )


async def list_for_org(
    session: AsyncSession,
    org_ids: set[UUID],
    page: int,
    page_size: int,
    vertical: str | None = None,
    visible_sites: set[UUID] | None = None,
) -> tuple[list[SiteRead], int]:
    base = select(Site).where(Site.organization_id.in_(org_ids))
    if visible_sites is not None:
        base = base.where(Site.id.in_(visible_sites))
    if vertical is not None:
        base = base.where(Site.vertical == _vertical_from_str(vertical))
    total = (
        await session.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()
    result = await session.execute(
        base.order_by(Site.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return [_to_read(s) for s in result.scalars().all()], total


async def get(
    session: AsyncSession, org_ids: set[UUID], site_id: UUID,
    visible_sites: set[UUID] | None = None,
) -> SiteRead:
    if visible_sites is not None and site_id not in visible_sites:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Site not found")
    site = await _load(session, org_ids, site_id)
    return _to_read(site)


async def create(
    session: AsyncSession, org_id: UUID, payload: SiteCreate
) -> SiteRead:
    vertical = _vertical_from_str(payload.vertical)
    nerc_cip = _validate_nerc_cip_field(vertical, payload.nerc_cip_classification)
    await _validate_contractor_in_org(session, org_id, payload.contractor_id)
    site = Site(
        organization_id=org_id,
        name=payload.name,
        vertical=vertical,
        location_text=payload.location_text,
        centroid=geopoint_to_ewkt(payload.centroid),
        capacity_mw=payload.capacity_mw,
        commissioned_date=payload.commissioned_date,
        module_count=payload.module_count,
        module_wp=payload.module_wp,
        nerc_cip_classification=nerc_cip,
        settings=payload.settings,
        contractor_id=payload.contractor_id,
    )
    session.add(site)
    await session.commit()
    await session.refresh(site)
    return _to_read(site)


async def update(
    session: AsyncSession,
    org_id: UUID,
    site_id: UUID,
    payload: SiteUpdate,
) -> SiteRead:
    # Writes stay scoped to the caller's own org — a parent-org admin can
    # read a sub-org's site but not mutate it (PR 2 policy; revisit in PR 4).
    site = await _load(session, {org_id}, site_id)
    data = payload.model_dump(exclude_unset=True)
    if "vertical" in data:
        site.vertical = _vertical_from_str(data.pop("vertical"))
    if "centroid" in data:
        c = data.pop("centroid")
        site.centroid = (
            f"SRID=4326;POINT({c['lng']} {c['lat']})" if c is not None else None
        )
    if "nerc_cip_classification" in data:
        # Validate against the site's final vertical (after the
        # vertical-update above, if any).
        site.nerc_cip_classification = _validate_nerc_cip_field(
            site.vertical, data.pop("nerc_cip_classification"),
        )
    if "contractor_id" in data:
        await _validate_contractor_in_org(session, org_id, data["contractor_id"])
    for k, v in data.items():
        setattr(site, k, v)
    await session.commit()
    await session.refresh(site)
    return _to_read(site)


async def delete(session: AsyncSession, org_id: UUID, site_id: UUID) -> None:
    site = await _load(session, {org_id}, site_id)
    await session.delete(site)
    await session.commit()


async def move_to_org(
    session: AsyncSession,
    site_id: UUID,
    target_org_id: UUID,
    accessible: set[UUID],
) -> SiteRead:
    """Move a site to another org within the caller's accessible tree
    (customer-org-hierarchy PR 4). Both the site's current org and the
    target must be in `accessible` (a parent-admin's own subtree, or every
    org for staff): 404 if the site isn't accessible, 422 if the target
    isn't. The route authorizes the caller before calling this."""
    site = await _load(session, accessible, site_id)
    if target_org_id not in accessible:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Target organization not found",
        )
    site.organization_id = target_org_id
    await session.commit()
    await session.refresh(site)
    return _to_read(site)


async def _load(session: AsyncSession, org_ids: set[UUID], site_id: UUID) -> Site:
    result = await session.execute(
        select(Site).where(Site.id == site_id, Site.organization_id.in_(org_ids))
    )
    site = result.scalar_one_or_none()
    if not site:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Site not found")
    return site
