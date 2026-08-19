"""Tiny PostGIS helpers used by services to round-trip POINT geometries."""
from __future__ import annotations

from geoalchemy2.shape import to_shape

from app.schemas.common import GeoPoint


def wkb_to_geopoint(wkb_element) -> GeoPoint | None:
    if wkb_element is None:
        return None
    shape = to_shape(wkb_element)
    return GeoPoint(lat=shape.y, lng=shape.x)


def geopoint_to_ewkt(point: GeoPoint | None) -> str | None:
    """SRID-tagged WKT for INSERT/UPDATE — geoalchemy2 accepts EWKT directly."""
    if point is None:
        return None
    return f"SRID=4326;POINT({point.lng} {point.lat})"
