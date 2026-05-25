from __future__ import annotations

"""UTM zone lookup utilities.

Transform chain
---------------
  Input:  WGS84 geographic (EPSG:4326) lon/lat
  Output: EPSG code string for the WGS84 UTM zone (e.g. 'EPSG:32617')

Pure arithmetic — no pyproj dependency, so this module is always importable
even in environments where the full geo stack is not installed.
"""

from shapely.geometry import Polygon


__all__ = [
    "utm_epsg_for_lonlat",
    "utm_epsg_for_polygon",
]


def utm_epsg_for_lonlat(lon: float, lat: float) -> str | None:
    """Return the EPSG code string for the WGS84 UTM zone containing ``(lon, lat)``.

    UTM zones span 6° of longitude (zone 1 = 180°W..174°W).  The hemisphere
    suffix is determined by the sign of ``lat``:

      - lat >= 0  -> Northern hemisphere (EPSG 32600..32660)
      - lat <  0  -> Southern hemisphere (EPSG 32700..32760)

    Returns ``None`` for polar latitudes (>84°N or <80°S) where UTM is
    undefined — the caller should fall back to an equal-area projection such
    as EPSG:6933 (EASE-Grid 2.0 Global).

    Parameters
    ----------
    lon:
        Longitude in degrees, WGS84 (-180..+180).
    lat:
        Latitude in degrees, WGS84 (-90..+90).

    Examples
    --------
    >>> utm_epsg_for_lonlat(-83.5, 38.0)
    'EPSG:32617'
    >>> utm_epsg_for_lonlat(2.35, 48.86)
    'EPSG:32631'
    >>> utm_epsg_for_lonlat(0.0, 90.0) is None
    True
    """
    if lat >= 84.0 or lat < -80.0:
        return None  # Outside UTM applicability; caller falls back to EASE-Grid 2.0.

    # Zone numbers 1..60; zone 1 starts at 180°W.
    zone = int((lon + 180.0) // 6.0) + 1
    zone = max(1, min(60, zone))

    if lat >= 0.0:
        epsg = 32600 + zone   # WGS84 / UTM zone N
    else:
        epsg = 32700 + zone   # WGS84 / UTM zone S

    return f"EPSG:{epsg}"


def utm_epsg_for_polygon(polygon_wgs84: Polygon) -> str | None:
    """Return the UTM EPSG code for the zone containing ``polygon_wgs84``'s centroid.

    Convenience wrapper around :func:`utm_epsg_for_lonlat`.  Returns ``None``
    when the polygon is empty/degenerate or when the centroid falls in a polar
    region where UTM is undefined.

    Parameters
    ----------
    polygon_wgs84:
        A shapely Polygon in WGS84 geographic coordinates (EPSG:4326).
    """
    if polygon_wgs84 is None or polygon_wgs84.is_empty:
        return None
    centroid = polygon_wgs84.centroid
    return utm_epsg_for_lonlat(float(centroid.x), float(centroid.y))
