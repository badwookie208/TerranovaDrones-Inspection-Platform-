from __future__ import annotations

"""Polygon area, distance, and centroid helpers.

All public functions accept WGS84 geographic inputs (EPSG:4326) and perform
the reprojection to a metric CRS internally.

Transform chain for area functions
-----------------------------------
  Input CRS:   WGS84 / EPSG:4326 (geographic)
  Working CRS: UTM zone of centroid (EPSG:326xx / 327xx); fallback EPSG:6933
               NSIDC EASE-Grid 2.0 Global Equal-Area for polar latitudes.
  Output:      scalar float (m² or acres) — no CRS on the scalar.

Rationale for UTM over a single global equal-area projection
------------------------------------------------------------
UTM introduces <0.1 % area error within each zone.  For panel-scale polygons
(~2 m × 1 m) the error is negligible; for field-scale polygons (10–200 ha)
it stays well below the agronomic reporting threshold.  EPSG:6933 is kept as
a safety-net for high-latitude captures.
"""

import logging
import math
from typing import Any

from geo.utm import utm_epsg_for_lonlat


logger = logging.getLogger(__name__)

_M2_TO_ACRES: float = 0.000247105
"""Exact conversion factor: 1 m² = 0.000247105 acres (1 acre = 4046.8564224 m²)."""

__all__ = [
    "polygon_area_in_m2",
    "polygon_area_in_acres",
    "polygon_centroid_lonlat",
    "distance_m_between",
]


def polygon_area_in_m2(
    polygon_wgs84: Any,
    *,
    fallback_crs: str = "EPSG:6933",
) -> float | None:
    """Return the area of ``polygon_wgs84`` in square metres.

    Strategy
    --------
    1. Compute the polygon centroid in WGS84 lon/lat.
    2. Select the UTM zone for that centroid (EPSG:326xx/327xx) or fall back to
       ``fallback_crs`` (default EPSG:6933, EASE-Grid 2.0 Global Equal-Area)
       for polar latitudes (>84°N or <80°S).
    3. Reproject via ``geopandas.GeoSeries.to_crs`` and read the ``.area``
       attribute on the projected geometry.

    Returns ``None`` — never raises — when:
      - ``polygon_wgs84`` is ``None`` or empty.
      - geopandas / pyproj is not importable (dep gate).
      - The reprojection fails for any reason.

    Logs at DEBUG, not WARNING, on soft failures (this is called inside
    tight detection loops).

    Parameters
    ----------
    polygon_wgs84:
        Shapely Polygon in WGS84 geographic coordinates (EPSG:4326).
    fallback_crs:
        Equal-area CRS to use when the centroid is outside UTM applicability.
        Default EPSG:6933.  Override with a hemispheric equal-area CRS if your
        fleet operates exclusively in a polar region.
    """
    if polygon_wgs84 is None or polygon_wgs84.is_empty:
        return None

    try:
        import geopandas as gpd  # type: ignore[import-untyped]
    except ImportError:
        logger.debug(
            "polygon_area_in_m2: geopandas not installed — returning None "
            "(area_m2 will be omitted on the detection)"
        )
        return None

    try:
        gs = gpd.GeoSeries([polygon_wgs84], crs="EPSG:4326")
        centroid = gs.iloc[0].centroid
        utm = utm_epsg_for_lonlat(float(centroid.x), float(centroid.y))
        equal_area_crs = utm if utm is not None else fallback_crs
        projected = gs.to_crs(equal_area_crs)
        return float(projected.iloc[0].area)
    except Exception as exc:
        logger.debug(
            "polygon_area_in_m2: reprojection failed (%s); returning None", exc
        )
        return None


def polygon_area_in_acres(
    polygon_wgs84: Any,
    *,
    fallback_crs: str = "EPSG:6933",
) -> float | None:
    """Return the area of ``polygon_wgs84`` in acres.

    Convenience wrapper: calls :func:`polygon_area_in_m2` and multiplies by
    ``0.000247105`` (acres per m²).  Returns ``None`` on any failure.

    Parameters
    ----------
    polygon_wgs84:
        Shapely Polygon in WGS84 geographic coordinates (EPSG:4326).
    fallback_crs:
        Forwarded to :func:`polygon_area_in_m2`.
    """
    m2 = polygon_area_in_m2(polygon_wgs84, fallback_crs=fallback_crs)
    if m2 is None:
        return None
    return float(m2 * _M2_TO_ACRES)


def polygon_centroid_lonlat(polygon_wgs84: Any) -> tuple[float, float] | None:
    """Return the (lon, lat) centroid of ``polygon_wgs84``, or ``None``.

    Uses shapely's ``.centroid`` property.  Returns ``None`` when the polygon
    is ``None``, empty, or raises during centroid computation (degenerate ring).

    Returns
    -------
    (lon, lat) tuple in WGS84 degrees, or ``None``.
    """
    if polygon_wgs84 is None:
        return None
    try:
        if polygon_wgs84.is_empty:
            return None
        c = polygon_wgs84.centroid
        return (float(c.x), float(c.y))
    except Exception:
        return None


def distance_m_between(
    a_lonlat: tuple[float, float],
    b_lonlat: tuple[float, float],
) -> float:
    """Haversine distance between two WGS84 points, in metres.

    Suitable for UI display and audit logging.  NOT survey-grade — use a
    geodesic library (e.g. ``pyproj.Geod.inv``) when centimetre accuracy is
    required (e.g. RTK/PPK offset calculations).

    Parameters
    ----------
    a_lonlat:
        (lon, lat) of the first point in WGS84 degrees.
    b_lonlat:
        (lon, lat) of the second point in WGS84 degrees.
    """
    lon1, lat1 = a_lonlat
    lon2, lat2 = b_lonlat

    R = 6_371_000.0  # WGS84 mean radius in metres

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    )
    return float(R * 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a)))
