"""Site CRUD, scoped to the caller's organization."""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Site, VerticalType
from app.schemas.site import SiteCreate, SiteRead, SiteUpdate
from app.services._geo import geopoint_to_ewkt, wkb_to_geopoint


def _vertical_from_str(v: str) -> VerticalType:
    try:
        return VerticalType(v)
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid vertical: {v}",
        ) from e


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
        settings=site.settings or {},
        created_at=site.created_at,
        updated_at=site.updated_at,
    )


async def list_for_org(
    session: AsyncSession, org_id: UUID, page: int, page_size: int
) -> tuple[list[SiteRead], int]:
    base = select(Site).where(Site.organization_id == org_id)
    total = (
        await session.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()
    result = await session.execute(
        base.order_by(Site.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return [_to_read(s) for s in result.scalars().all()], total


async def get(session: AsyncSession, org_id: UUID, site_id: UUID) -> SiteRead:
    site = await _load(session, org_id, site_id)
    return _to_read(site)


async def create(
    session: AsyncSession, org_id: UUID, payload: SiteCreate
) -> SiteRead:
    site = Site(
        organization_id=org_id,
        name=payload.name,
        vertical=_vertical_from_str(payload.vertical),
        location_text=payload.location_text,
        centroid=geopoint_to_ewkt(payload.centroid),
        capacity_mw=payload.capacity_mw,
        commissioned_date=payload.commissioned_date,
        module_count=payload.module_count,
        module_wp=payload.module_wp,
        settings=payload.settings,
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
    site = await _load(session, org_id, site_id)
    data = payload.model_dump(exclude_unset=True)
    if "vertical" in data:
        site.vertical = _vertical_from_str(data.pop("vertical"))
    if "centroid" in data:
        c = data.pop("centroid")
        site.centroid = (
            f"SRID=4326;POINT({c['lng']} {c['lat']})" if c is not None else None
        )
    for k, v in data.items():
        setattr(site, k, v)
    await session.commit()
    await session.refresh(site)
    return _to_read(site)


async def delete(session: AsyncSession, org_id: UUID, site_id: UUID) -> None:
    site = await _load(session, org_id, site_id)
    await session.delete(site)
    await session.commit()


async def _load(session: AsyncSession, org_id: UUID, site_id: UUID) -> Site:
    result = await session.execute(
        select(Site).where(Site.id == site_id, Site.organization_id == org_id)
    )
    site = result.scalar_one_or_none()
    if not site:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Site not found")
    return site
