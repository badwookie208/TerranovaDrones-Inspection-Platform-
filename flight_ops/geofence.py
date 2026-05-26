"""
Geofence + LAANC airspace utilities for the flight-ops layer.

Per ADR-0026 §"Forward work" Priority 1, this module provides:

1. Point-in-polygon checks against a geofence (with optional meter-scale
   buffer tolerance).
2. Mission-level validation: returns the list of waypoints that violate
   a supplied geofence (horizontal-position constraint).
3. Polygon union + meter-buffered helper (factors out the UTM-projection
   pattern). Used by ``targets/substation.py`` for bay-polygon geofence
   buffering as of reviewer-agent 2026-06-30 m1 closure. ``targets/
   solar_array.py`` continues to inline UTM projection because its grid-
   generation math reuses the same projection across both row-spacing
   computation AND boundary buffering — calling ``union_polygons_buffered``
   would re-project unnecessarily.
4. LAANC airspace interface with a stub implementation + scaffold for
   future FAA UAS Facility Maps integration.

Why geofence + LAANC live in the SAME module
---------------------------------------------
Both answer the same operator question — "is this waypoint a legal place
for the drone to be?" Geofence is the operator's site-boundary constraint
(stay inside this polygon); LAANC is the FAA's airspace constraint (don't
exceed this altitude in this location). At candidate-stage adoption,
``tnv/flight_ops.py`` will call both validators before allowing a Mission
to be uploaded to a vendor adapter.

LAANC scaffold status
---------------------
``StubLaancLookup`` returns 400 ft uncontrolled-airspace default (FAA
Part 107 §107.51(b) default ceiling) for any (lat, lon). Useful for
tests + non-US deployments where FAA LAANC doesn't apply.

``FaaUasFacilityMapLookup`` is the real integration path — queries the
FAA's UAS Facility Maps API to retrieve the max-altitude ceiling for a
location. Raises ``NotImplementedError`` until adoption — same scaffold
discipline as ``DjiMsdkExporter``. Per ADR-0025 + ADR-0026, real LAANC
integration is operator-side + cost-gated (requires LAANC-approved
service provider credentials).
"""

from __future__ import annotations

import json
import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Iterable, Literal, Optional, Union

import pyproj
from shapely.geometry import Point, Polygon, shape
from shapely.ops import transform as shapely_transform, unary_union

from flight_ops.mission import Mission


# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

FAA_PART_107_DEFAULT_CEILING_FT: float = 400.0
FAA_PART_107_DEFAULT_CEILING_M: float = FAA_PART_107_DEFAULT_CEILING_FT * 0.3048

ViolationReason = Literal[
    "outside_geofence",
    "exceeds_laanc_ceiling",
    "exceeds_mission_max_altitude_agl",
]


@dataclass(frozen=True)
class GeofenceViolation:
    """A single waypoint that fails a geofence or LAANC check."""

    waypoint_index: int
    lat: float
    lon: float
    alt_m_wgs84: float
    reason: ViolationReason
    detail: str  # human-readable; surfaced in tnv/flight_ops.py operator messages


# --------------------------------------------------------------------------- #
# Geofence parsing + UTM helpers
# --------------------------------------------------------------------------- #


def _parse_geofence(geofence_geojson: Union[str, dict[str, Any]]) -> Polygon:
    """Parse a GeoJSON Polygon string or dict into a shapely Polygon.

    Raises ValueError if the geometry is not a Polygon.
    """
    if isinstance(geofence_geojson, str):
        obj = json.loads(geofence_geojson)
    else:
        obj = geofence_geojson
    geom = shape(obj)
    if not isinstance(geom, Polygon):
        raise ValueError(
            f"geofence must be a GeoJSON Polygon; got {geom.geom_type}"
        )
    if geom.is_empty:
        raise ValueError("geofence Polygon is empty")
    return geom


def _utm_epsg_for_lonlat(lon: float, lat: float) -> int:
    """Compute the WGS84 UTM EPSG code for the given lon/lat."""
    zone = math.floor((lon + 180.0) / 6.0) + 1
    return (32600 if lat >= 0 else 32700) + zone


def _utm_transformers(centroid: Point) -> tuple[Any, Any]:
    """Return (to_utm, to_wgs) shapely-compatible transform callables."""
    utm_epsg = _utm_epsg_for_lonlat(centroid.x, centroid.y)
    to_utm = pyproj.Transformer.from_crs(
        "EPSG:4326", f"EPSG:{utm_epsg}", always_xy=True
    ).transform
    to_wgs = pyproj.Transformer.from_crs(
        f"EPSG:{utm_epsg}", "EPSG:4326", always_xy=True
    ).transform
    return to_utm, to_wgs


# --------------------------------------------------------------------------- #
# Point-in-geofence
# --------------------------------------------------------------------------- #


def is_point_in_geofence(
    lat: float,
    lon: float,
    geofence_geojson: Union[str, dict[str, Any]],
    *,
    buffer_m: float = 0.0,
) -> bool:
    """Return whether (lat, lon) is inside (or on the boundary of) the geofence.

    Parameters
    ----------
    lat, lon
        Point coordinates in WGS84.
    geofence_geojson
        GeoJSON Polygon (string or dict).
    buffer_m
        Optional tolerance in meters. Positive values expand the geofence
        outward — useful for "treat near-edge waypoints as inside" semantics.
        Negative values are not supported (use a tighter geofence instead).
        Default 0.0 — exact intersection check.

    Returns
    -------
    True if the point is inside (or on) the geofence (possibly buffered).
    """
    if not (-90.0 <= lat <= 90.0):
        raise ValueError(f"lat={lat} outside [-90, 90]")
    if not (-180.0 <= lon <= 180.0):
        raise ValueError(f"lon={lon} outside [-180, 180]")
    if buffer_m < 0:
        raise ValueError(
            f"buffer_m={buffer_m} must be >= 0 (use a tighter geofence for "
            "stricter constraints)"
        )
    polygon = _parse_geofence(geofence_geojson)
    point = Point(lon, lat)
    if buffer_m == 0.0:
        return polygon.intersects(point)
    # Project to UTM for meter-accurate buffer.
    to_utm, _ = _utm_transformers(polygon.centroid)
    utm_polygon = shapely_transform(to_utm, polygon)
    utm_point = shapely_transform(to_utm, point)
    buffered = utm_polygon.buffer(buffer_m)
    return buffered.intersects(utm_point)


# --------------------------------------------------------------------------- #
# Mission-level validation
# --------------------------------------------------------------------------- #


def validate_mission_against_geofence(
    mission: Mission,
    geofence_geojson: Optional[Union[str, dict[str, Any]]] = None,
    *,
    buffer_m: float = 0.0,
) -> list[GeofenceViolation]:
    """Return waypoints that fall outside the supplied geofence.

    If ``geofence_geojson`` is None, falls back to ``mission.geofence_geojson``.
    If that is also None, returns an empty list (no constraint to enforce).

    Per ADR-0025 + ADR-0026, called at candidate-stage adoption time from
    ``tnv/flight_ops.py`` before vendor-adapter upload. Scaffold-stage
    callers can use this directly to surface violations early.
    """
    effective_geofence = geofence_geojson or mission.geofence_geojson
    if effective_geofence is None:
        return []
    polygon = _parse_geofence(effective_geofence)

    # Optionally pre-project + buffer once (not per-waypoint) for performance.
    if buffer_m > 0:
        to_utm, _ = _utm_transformers(polygon.centroid)
        utm_polygon = shapely_transform(to_utm, polygon)
        buffered_utm = utm_polygon.buffer(buffer_m)
    else:
        to_utm = None
        buffered_utm = None

    violations: list[GeofenceViolation] = []
    for wp in mission.waypoints:
        point_wgs = Point(wp.lon, wp.lat)
        if buffer_m == 0.0:
            inside = polygon.intersects(point_wgs)
        else:
            utm_point = shapely_transform(to_utm, point_wgs)
            inside = buffered_utm.intersects(utm_point)
        if not inside:
            violations.append(
                GeofenceViolation(
                    waypoint_index=wp.index,
                    lat=wp.lat,
                    lon=wp.lon,
                    alt_m_wgs84=wp.alt_m_wgs84,
                    reason="outside_geofence",
                    detail=(
                        f"Waypoint {wp.index} at ({wp.lat:.6f}, {wp.lon:.6f}) is "
                        f"outside the geofence (buffer={buffer_m} m)."
                    ),
                )
            )
    return violations


# --------------------------------------------------------------------------- #
# Polygon union + buffered helper
# --------------------------------------------------------------------------- #


def union_polygons_buffered(
    polygons_geojson: Iterable[Union[str, dict[str, Any]]],
    *,
    buffer_m: float = 0.0,
) -> dict[str, Any]:
    """Union a set of GeoJSON Polygons + buffer by ``buffer_m`` meters.

    Returns the result as a GeoJSON-compatible dict (Polygon or MultiPolygon
    depending on whether the inputs union into one piece).

    Factors out the UTM-projection pattern that ``targets/solar_array.py``
    and ``targets/substation.py`` previously inlined. Both planners can
    eventually migrate to call this helper for symmetry; not done in this
    commit to keep the change bounded.
    """
    if buffer_m < 0:
        raise ValueError(f"buffer_m={buffer_m} must be >= 0")
    polygons: list[Polygon] = []
    for g in polygons_geojson:
        if isinstance(g, str):
            obj = json.loads(g)
        else:
            obj = g
        geom = shape(obj)
        if not isinstance(geom, Polygon):
            raise ValueError(
                f"all inputs must be GeoJSON Polygons; got {geom.geom_type}"
            )
        polygons.append(geom)
    if not polygons:
        raise ValueError("polygons_geojson must contain at least one Polygon")
    union_wgs = unary_union(polygons)
    if buffer_m == 0.0:
        return union_wgs.__geo_interface__
    to_utm, to_wgs = _utm_transformers(union_wgs.centroid)
    union_utm = shapely_transform(to_utm, union_wgs)
    buffered_utm = union_utm.buffer(buffer_m)
    buffered_wgs = shapely_transform(to_wgs, buffered_utm)
    return buffered_wgs.__geo_interface__


# --------------------------------------------------------------------------- #
# LAANC airspace interface + stub + FAA scaffold
# --------------------------------------------------------------------------- #


class LaancAirspaceLookup(ABC):
    """Abstract LAANC airspace ceiling lookup.

    Implementations return the max-altitude-AGL allowed at a given (lat, lon)
    per the prevailing airspace classification. Used by
    ``validate_mission_against_laanc`` to flag waypoints whose altitude
    exceeds the ceiling.
    """

    @abstractmethod
    def max_altitude_ft_agl(self, lat: float, lon: float) -> float:
        """Return the max allowed altitude in feet AGL at the location."""


class StubLaancLookup(LaancAirspaceLookup):
    """Returns the FAA Part 107 §107.51(b) default ceiling (400 ft AGL) everywhere.

    Suitable for tests + non-US deployments where FAA LAANC doesn't apply.
    Operators choosing this stub accept that the lookup does NOT account for
    controlled airspace (Class B/C/D/E surface) — they must enforce that
    operator-side.
    """

    DEFAULT_MAX_ALTITUDE_FT_AGL: float = FAA_PART_107_DEFAULT_CEILING_FT

    def max_altitude_ft_agl(self, lat: float, lon: float) -> float:
        if not (-90.0 <= lat <= 90.0):
            raise ValueError(f"lat={lat} outside [-90, 90]")
        if not (-180.0 <= lon <= 180.0):
            raise ValueError(f"lon={lon} outside [-180, 180]")
        return self.DEFAULT_MAX_ALTITUDE_FT_AGL


class FaaUasFacilityMapLookup(LaancAirspaceLookup):
    """Real FAA UAS Facility Maps integration — SCAFFOLD; raises NotImplementedError.

    Per ADR-0025 + ADR-0026 §"Forward work", real LAANC integration is
    operator-side + cost-gated (requires LAANC-approved service provider
    credentials + UAS Facility Maps API access).

    Candidate-stage advancement requires:
    - Operator IT lead onboards a LAANC-approved service provider.
    - Credentials + per-tenant DPA in place.
    - Real LAANC ceiling lookup tested against the FAA UAS Facility Maps
      published data.
    """

    def max_altitude_ft_agl(self, lat: float, lon: float) -> float:
        # Pre-validation per the scaffold-pre-validation discipline
        # (candidate-promotion-checklist §Code; reviewer-agent 2026-06-30 M2).
        # Mirrors StubLaancLookup validation.
        if not (-90.0 <= lat <= 90.0):
            raise ValueError(f"lat={lat} outside [-90, 90]")
        if not (-180.0 <= lon <= 180.0):
            raise ValueError(f"lon={lon} outside [-180, 180]")
        raise NotImplementedError(
            "FaaUasFacilityMapLookup is a SCAFFOLD per ADR-0026 §'Forward work'. "
            "Use StubLaancLookup for tests + non-US deployments. Real FAA LAANC "
            "integration requires operator-side credentials + per-tenant DPA — "
            "see docs/adr/ADR-0026-flight-ops-module-scaffold-dji-msdk.md."
        )


def validate_mission_against_laanc(
    mission: Mission,
    laanc_lookup: LaancAirspaceLookup,
) -> list[GeofenceViolation]:
    """Return waypoints whose altitude exceeds the LAANC ceiling at their location.

    Altitude check semantics (scaffold approximation): uses
    ``mission.home_alt_m_wgs84`` as the ground-level proxy; computes per-
    waypoint AGL as ``wp.alt_m_wgs84 - home_alt_m_wgs84``; flags violations
    against ``laanc_lookup.max_altitude_ft_agl(wp.lat, wp.lon) * 0.3048``.

    Future refinement (NOT in this scaffold): use a real DEM/terrain model
    for per-waypoint ground elevation rather than the home-altitude proxy.
    Documented in ADR-0026 §"Forward work".
    """
    violations: list[GeofenceViolation] = []
    home_alt = mission.home_alt_m_wgs84
    for wp in mission.waypoints:
        agl_m = wp.alt_m_wgs84 - home_alt
        if agl_m < 0:
            # Below home altitude — skip (below-terrain shouldn't be flagged
            # as LAANC-ceiling violation; that's a different problem).
            continue
        ceiling_ft = laanc_lookup.max_altitude_ft_agl(wp.lat, wp.lon)
        ceiling_m = ceiling_ft * 0.3048
        if agl_m > ceiling_m:
            violations.append(
                GeofenceViolation(
                    waypoint_index=wp.index,
                    lat=wp.lat,
                    lon=wp.lon,
                    alt_m_wgs84=wp.alt_m_wgs84,
                    reason="exceeds_laanc_ceiling",
                    detail=(
                        f"Waypoint {wp.index} AGL={agl_m:.1f} m exceeds LAANC "
                        f"ceiling={ceiling_m:.1f} m ({ceiling_ft:.0f} ft) at "
                        f"({wp.lat:.6f}, {wp.lon:.6f})."
                    ),
                )
            )
    return violations


__all__ = [
    "GeofenceViolation",
    "ViolationReason",
    "is_point_in_geofence",
    "validate_mission_against_geofence",
    "union_polygons_buffered",
    "LaancAirspaceLookup",
    "StubLaancLookup",
    "FaaUasFacilityMapLookup",
    "validate_mission_against_laanc",
    "FAA_PART_107_DEFAULT_CEILING_FT",
    "FAA_PART_107_DEFAULT_CEILING_M",
]
