"""Read + geo-matching over the platform-scoped pilot directory.

Pilots are shared across all orgs (not org-scoped), so these queries take no
``org_id`` — any authenticated user may browse the directory and find pilots
whose service radius reaches their site. See
docs/scoping/competitive-managed-services-tier-2026-06-28.md.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Pilot
from app.schemas.pilot import AvailablePilot, PilotRead
from app.services._geo import wkb_to_geopoint


def _to_read(pilot: Pilot) -> PilotRead:
    return PilotRead(
        id=pilot.id,
        name=pilot.name,
        email=pilot.email,
        credential_level=pilot.credential_level,
        certifications=pilot.certifications or [],
        home_location=wkb_to_geopoint(pilot.home_location),
        service_radius_km=pilot.service_radius_km,
        accepts_substation=pilot.accepts_substation,
        pilot_fee_usd=pilot.pilot_fee_usd,
        platform_markup_pct=pilot.platform_markup_pct,
        status=pilot.status,
        created_at=pilot.created_at,
        updated_at=pilot.updated_at,
    )


async def list_active(
    session: AsyncSession, page: int, page_size: int
) -> tuple[list[PilotRead], int]:
    base = select(Pilot).where(Pilot.status == "active")
    total = (
        await session.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()
    result = await session.execute(
        base.order_by(Pilot.name)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return [_to_read(p) for p in result.scalars().all()], total


async def available_near(
    session: AsyncSession,
    site_lat: float,
    site_lng: float,
    accepts_substation: bool = False,
) -> list[AvailablePilot]:
    """Active pilots whose service radius reaches the site point, nearest-first.

    Distance is spherical metres (``ST_DistanceSphere``); a pilot qualifies when
    that distance is within their own ``service_radius_km``. Pilots without a
    ``home_location`` can't be matched and are excluded. When ``accepts_substation``
    is set, only substation-cleared pilots are returned (Q3 separate track).
    """
    # ST_MakePoint takes (X=lng, Y=lat); tag it SRID 4326 to match home_location.
    site_point = func.ST_SetSRID(func.ST_MakePoint(site_lng, site_lat), 4326)
    distance_m = func.ST_DistanceSphere(Pilot.home_location, site_point)

    query = select(Pilot, distance_m.label("distance_m")).where(
        Pilot.status == "active",
        Pilot.home_location.isnot(None),
        distance_m <= Pilot.service_radius_km * 1000.0,
    )
    if accepts_substation:
        query = query.where(Pilot.accepts_substation.is_(True))
    query = query.order_by(distance_m)

    rows = (await session.execute(query)).all()
    return [
        AvailablePilot(
            id=pilot.id,
            name=pilot.name,
            credential_level=pilot.credential_level,
            certifications=pilot.certifications or [],
            accepts_substation=pilot.accepts_substation,
            service_radius_km=pilot.service_radius_km,
            distance_km=round(distance_m_val / 1000.0, 2),
        )
        for pilot, distance_m_val in rows
    ]
