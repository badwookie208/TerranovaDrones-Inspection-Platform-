"""Spatial match: defect GPS → asset (typically a Module).

Strategy in order:
  1. ST_Contains — asset polygon contains the defect point.
  2. Nearest ST_DWithin within `radius_meters` (geography distance).
  3. None — defect remains unmapped.
"""
from __future__ import annotations

from typing import Any, Sequence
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


# Batched form of the above: unnest the points into a CTE and resolve each one
# with the same ST_Contains → nearest-ST_DWithin → None precedence in a single
# round-trip per chunk. Removes the per-defect N+1 (two queries per defect) that
# made utility-scale ingestion (~tens of thousands of defects) crawl.
_BATCH_MATCH_SQL = text(
    """
    WITH pts AS (
        SELECT t.ord - 1 AS idx,
               ST_SetSRID(ST_MakePoint(t.lng, t.lat), 4326) AS geom
        FROM unnest(CAST(:lngs AS double precision[]),
                    CAST(:lats AS double precision[]))
             WITH ORDINALITY AS t(lng, lat, ord)
    )
    SELECT pts.idx,
        COALESCE(
            (SELECT a.id FROM assets a
             WHERE a.site_id = :site_id AND a.asset_type = :asset_type
               AND a.geometry IS NOT NULL
               AND ST_Contains(a.geometry, pts.geom)
             LIMIT 1),
            (SELECT a.id FROM assets a
             WHERE a.site_id = :site_id AND a.asset_type = :asset_type
               AND a.geometry IS NOT NULL
               AND ST_DWithin(a.geometry::geography, pts.geom::geography, :radius)
             ORDER BY a.geometry::geography <-> pts.geom::geography
             LIMIT 1)
        ) AS asset_id
    FROM pts
    ORDER BY pts.idx
    """
)


async def match_defects_to_assets_batch(
    session: AsyncSession,
    site_id: UUID,
    points: Sequence[tuple[float, float]],
    *,
    radius_meters: float = 1.0,
    asset_type: AssetType = AssetType.MODULE,
    chunk_size: int = 1000,
) -> list[UUID | None]:
    """Batch equivalent of :func:`match_defect_to_asset` over many points.

    ``points`` is a sequence of ``(lat, lng)``. For each point returns the asset
    polygon that CONTAINS it, else the NEAREST asset within ``radius_meters``,
    else ``None`` — identical precedence to the single-point matcher — with one
    query per ``chunk_size`` points instead of two per point. Results are in the
    same order as ``points``.
    """
    out: list[UUID | None] = []
    for start in range(0, len(points), chunk_size):
        chunk = points[start : start + chunk_size]
        params: dict[str, Any] = {
            "lngs": [lng for (_lat, lng) in chunk],
            "lats": [lat for (lat, _lng) in chunk],
            "site_id": str(site_id),
            "asset_type": asset_type.value,
            "radius": radius_meters,
        }
        rows = (await session.execute(_BATCH_MATCH_SQL, params)).all()
        out.extend(asset_id for (_idx, asset_id) in rows)
    return out
