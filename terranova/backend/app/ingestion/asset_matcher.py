"""Spatial match: defect GPS → asset (typically a Module).

Strategy in order:
  1. ST_Contains — asset polygon contains the defect point.
  2. Nearest ST_DWithin within `radius_meters` (geography distance).
  3. None — defect remains unmapped.
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AssetType


_CONTAINS_SQL = text(
    """
    SELECT id
    FROM assets
    WHERE site_id = :site_id
      AND asset_type = :asset_type
      AND geometry IS NOT NULL
      AND ST_Contains(geometry, ST_SetSRID(ST_MakePoint(:lng, :lat), 4326))
    LIMIT 1
    """
)


_NEAREST_SQL = text(
    """
    SELECT id
    FROM assets
    WHERE site_id = :site_id
      AND asset_type = :asset_type
      AND geometry IS NOT NULL
      AND ST_DWithin(
          geometry::geography,
          ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography,
          :radius
      )
    ORDER BY geometry::geography <-> ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography
    LIMIT 1
    """
)


async def match_defect_to_asset(
    session: AsyncSession,
    site_id: UUID,
    lat: float,
    lng: float,
    *,
    radius_meters: float = 1.0,
    asset_type: AssetType = AssetType.MODULE,
) -> UUID | None:
    params_contains = {
        "site_id": str(site_id),
        "asset_type": asset_type.value,
        "lat": lat,
        "lng": lng,
    }
    result = await session.execute(_CONTAINS_SQL, params_contains)
    found = result.scalar_one_or_none()
    if found is not None:
        return found

    params_nearest = {**params_contains, "radius": radius_meters}
    result = await session.execute(_NEAREST_SQL, params_nearest)
    return result.scalar_one_or_none()
