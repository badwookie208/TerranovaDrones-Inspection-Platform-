"""
Solar array → Mission planner.

Takes a solar array boundary (GeoJSON Polygon) + capture parameters and
emits a vendor-agnostic ``Mission`` with a boustrophedon (lawnmower) grid
of waypoints sized for thermal-inspection orthomosaic capture.

Domain conventions
------------------
- **Nadir gimbal**: -90° pitch. Standard for thermal panel inspection per
  IEC TS 62446-3 §6.2 (camera perpendicular to module plane for stable
  ε / minimal reflection).
- **Altitude**: operator-supplied; typical range 30-60 m AGL above the
  panels for thermal capture (yields ~2-4 cm/px GSD on a 640×512 sensor
  with ~45° HFOV). Constrained by Mission.max_altitude_m_agl ≤ 400 ft.
- **Side overlap**: operator-supplied; typical 0.60-0.70 (yields rows
  spaced at ~30-40 % of swath width). Drives row spacing.
- **Front overlap**: operator-supplied; typical 0.70-0.80 (yields
  interval-capture spacing along the row). At scaffold, front overlap is
  honored via interval-2s capture mode + operator-chosen flight speed —
  per-waypoint along-track spacing is NOT pre-computed; the vendor
  adapter's interval capture mode + flight speed determines actual
  along-track capture density.
- **Flight speed**: operator-supplied; typical 2-5 m/s for thermal
  capture (slower = less motion blur).

This is a SCAFFOLD-grade planner. Future refinements (named in
``build_solar_array_mission`` docstring §"Forward work"):
- Sun-azimuth-aware row orientation (rows perpendicular to sun azimuth
  reduce panel-glint contamination).
- Per-row gimbal-yaw heading lock (vs operator-supplied fixed heading).
- Hover-at-anomaly support (operator can specify previously-detected
  anomaly polygons → mission includes hover waypoints over those areas).
- Battery-aware mission segmentation (split into N missions if estimated
  flight time exceeds operator's battery budget).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional, Union

import pyproj
from shapely.geometry import Polygon, shape
from shapely.ops import transform as shapely_transform

from flight_ops.mission import GimbalAction, Mission, Waypoint


# --------------------------------------------------------------------------- #
# Tunable defaults per IEC TS 62446-3 §6.2 + platform thermography convention.
# These are starting points; operators override via SolarArrayMissionSpec.
# --------------------------------------------------------------------------- #

DEFAULT_GIMBAL_PITCH_DEG: float = -90.0  # nadir
DEFAULT_CAMERA_HFOV_DEG: float = 45.0    # Zenmuse XT2 / similar thermal sensors
DEFAULT_INTERVAL_CAPTURE_MODE: str = "interval_2s"
DEFAULT_GEOFENCE_BUFFER_M: float = 10.0  # extend boundary by 10 m for safety margin

# Operator-bounded ranges; cross-checked in SolarArrayMissionSpec.__post_init__.
ALTITUDE_MIN_M_AGL: float = 10.0
ALTITUDE_MAX_M_AGL: float = 120.0  # 400 ft Part 107 ceiling
OVERLAP_MIN: float = 0.30
OVERLAP_MAX: float = 0.95
CAMERA_HFOV_MIN_DEG: float = 10.0
CAMERA_HFOV_MAX_DEG: float = 120.0
FLIGHT_SPEED_MIN_M_S: float = 1.0
FLIGHT_SPEED_MAX_M_S: float = 15.0


@dataclass(frozen=True)
class SolarArrayMissionSpec:
    """Operator-supplied parameters for a solar-array inspection mission."""

    mission_id: str
    tenant_id: str
    site_id: str
    boundary_geojson: Union[str, dict[str, Any]]  # GeoJSON Polygon
    altitude_m_agl: float
    side_overlap: float  # [0, 1) — fraction of swath that overlaps neighbor row
    front_overlap: float  # [0, 1) — fraction of consecutive captures that overlap
    flight_speed_m_s: float
    home_lat: float
    home_lon: float
    home_alt_m_wgs84: float
    rtk_required: bool = True
    camera_horizontal_fov_deg: float = DEFAULT_CAMERA_HFOV_DEG
    gimbal_pitch_deg: float = DEFAULT_GIMBAL_PITCH_DEG
    geofence_buffer_m: float = DEFAULT_GEOFENCE_BUFFER_M
    capture_mode: str = DEFAULT_INTERVAL_CAPTURE_MODE

    def __post_init__(self) -> None:
        # Tenant isolation — first gate.
        for attr in ("mission_id", "tenant_id", "site_id"):
            value = getattr(self, attr)
            if not value or not value.strip():
                raise ValueError(
                    f"SolarArrayMissionSpec.{attr} must be a non-empty string; got {value!r}"
                )
        if not (ALTITUDE_MIN_M_AGL <= self.altitude_m_agl <= ALTITUDE_MAX_M_AGL):
            raise ValueError(
                f"SolarArrayMissionSpec.altitude_m_agl={self.altitude_m_agl} outside "
                f"[{ALTITUDE_MIN_M_AGL}, {ALTITUDE_MAX_M_AGL}] m AGL"
            )
        if not (OVERLAP_MIN <= self.side_overlap <= OVERLAP_MAX):
            raise ValueError(
                f"SolarArrayMissionSpec.side_overlap={self.side_overlap} outside "
                f"[{OVERLAP_MIN}, {OVERLAP_MAX}]"
            )
        if not (OVERLAP_MIN <= self.front_overlap <= OVERLAP_MAX):
            raise ValueError(
                f"SolarArrayMissionSpec.front_overlap={self.front_overlap} outside "
                f"[{OVERLAP_MIN}, {OVERLAP_MAX}]"
            )
        if not (CAMERA_HFOV_MIN_DEG <= self.camera_horizontal_fov_deg <= CAMERA_HFOV_MAX_DEG):
            raise ValueError(
                f"SolarArrayMissionSpec.camera_horizontal_fov_deg="
                f"{self.camera_horizontal_fov_deg} outside "
                f"[{CAMERA_HFOV_MIN_DEG}, {CAMERA_HFOV_MAX_DEG}] deg"
            )
        if not (FLIGHT_SPEED_MIN_M_S <= self.flight_speed_m_s <= FLIGHT_SPEED_MAX_M_S):
            raise ValueError(
                f"SolarArrayMissionSpec.flight_speed_m_s={self.flight_speed_m_s} outside "
                f"[{FLIGHT_SPEED_MIN_M_S}, {FLIGHT_SPEED_MAX_M_S}] m/s"
            )
        if self.geofence_buffer_m < 0:
            raise ValueError(
                f"SolarArrayMissionSpec.geofence_buffer_m={self.geofence_buffer_m} "
                "must be >= 0"
            )


# --------------------------------------------------------------------------- #
# UTM projection helpers
# --------------------------------------------------------------------------- #


def _utm_epsg_for_lonlat(lon: float, lat: float) -> int:
    """Compute the WGS84 UTM EPSG code for the given lon/lat."""
    zone = math.floor((lon + 180.0) / 6.0) + 1
    return (32600 if lat >= 0 else 32700) + zone


def _swath_width_m(altitude_m_agl: float, camera_hfov_deg: float) -> float:
    """Horizontal ground swath width visible to the camera at the given altitude."""
    return 2.0 * altitude_m_agl * math.tan(math.radians(camera_hfov_deg / 2.0))


# --------------------------------------------------------------------------- #
# Grid generation
# --------------------------------------------------------------------------- #


def _generate_boustrophedon_rows(
    utm_polygon: Polygon, row_spacing_m: float
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Build a boustrophedon (alternating-direction) set of row endpoints.

    Returns a list of (start_xy, end_xy) tuples in UTM meters, one per row.
    Rows run east-west; row spacing is along the north-south axis.

    Caller projects endpoints back to WGS84 to produce Waypoints.
    """
    if row_spacing_m <= 0:
        raise ValueError(f"row_spacing_m={row_spacing_m} must be positive")
    minx, miny, maxx, maxy = utm_polygon.bounds
    if maxy <= miny or maxx <= minx:
        raise ValueError(
            "utm_polygon has zero area (degenerate bounding box); cannot generate grid"
        )

    rows: list[tuple[tuple[float, float], tuple[float, float]]] = []
    y = miny
    direction_east = True
    while y <= maxy:
        if direction_east:
            start = (minx, y)
            end = (maxx, y)
        else:
            start = (maxx, y)
            end = (minx, y)
        rows.append((start, end))
        y += row_spacing_m
        direction_east = not direction_east

    return rows


def _heading_deg(start_xy: tuple[float, float], end_xy: tuple[float, float]) -> float:
    """Compute heading in degrees from north (0) clockwise.

    UTM y-axis is north-positive. heading = atan2(dx, dy).
    """
    dx = end_xy[0] - start_xy[0]
    dy = end_xy[1] - start_xy[1]
    rad = math.atan2(dx, dy)
    deg = math.degrees(rad)
    if deg < 0:
        deg += 360.0
    return deg


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #


def build_solar_array_mission(spec: SolarArrayMissionSpec) -> Mission:
    """Build a Mission for inspecting a solar array.

    Parameters
    ----------
    spec
        Operator-supplied parameters; see ``SolarArrayMissionSpec``.

    Returns
    -------
    Mission
        A vendor-agnostic mission with a boustrophedon grid of waypoints,
        a single nadir gimbal action with interval capture, and the
        operator-supplied boundary (expanded by ``geofence_buffer_m``)
        as the geofence.

    Notes
    -----
    Row spacing is computed from ``altitude_m_agl`` + ``camera_horizontal_fov_deg``
    + ``side_overlap``:

        swath_width = 2 * altitude * tan(hfov/2)
        row_spacing = swath_width * (1 - side_overlap)

    Waypoints are placed at row endpoints (one pair per row). The vendor
    adapter's interval capture mode + flight speed determine the actual
    along-track capture density — see module docstring §"Front overlap".

    Forward work (NOT in this scaffold):
    - Sun-azimuth-aware row orientation
    - Per-row gimbal-yaw heading lock
    - Hover-at-anomaly support
    - Battery-aware mission segmentation
    """
    # Parse boundary GeoJSON.
    if isinstance(spec.boundary_geojson, str):
        geojson_obj = json.loads(spec.boundary_geojson)
    else:
        geojson_obj = spec.boundary_geojson
    polygon_wgs = shape(geojson_obj)
    if not isinstance(polygon_wgs, Polygon):
        raise ValueError(
            f"boundary_geojson must be a GeoJSON Polygon; got {polygon_wgs.geom_type}"
        )
    if polygon_wgs.is_empty or polygon_wgs.area == 0:
        raise ValueError("boundary_geojson polygon is empty or has zero area")

    # Project to local UTM for meter-accurate grid generation.
    centroid_wgs = polygon_wgs.centroid
    utm_epsg = _utm_epsg_for_lonlat(centroid_wgs.x, centroid_wgs.y)
    to_utm = pyproj.Transformer.from_crs(
        "EPSG:4326", f"EPSG:{utm_epsg}", always_xy=True
    ).transform
    to_wgs = pyproj.Transformer.from_crs(
        f"EPSG:{utm_epsg}", "EPSG:4326", always_xy=True
    ).transform
    utm_polygon = shapely_transform(to_utm, polygon_wgs)

    # Compute row spacing.
    swath_m = _swath_width_m(spec.altitude_m_agl, spec.camera_horizontal_fov_deg)
    row_spacing_m = swath_m * (1.0 - spec.side_overlap)
    if row_spacing_m <= 0:
        raise ValueError(
            f"computed row_spacing_m={row_spacing_m} non-positive; check altitude / "
            "FOV / side_overlap inputs"
        )

    # Generate boustrophedon endpoints in UTM.
    utm_rows = _generate_boustrophedon_rows(utm_polygon, row_spacing_m)

    # Project endpoints back to WGS84 and build Waypoints.
    altitude_wgs84 = spec.home_alt_m_wgs84 + spec.altitude_m_agl
    waypoints: list[Waypoint] = []
    idx = 0
    for start_utm, end_utm in utm_rows:
        start_lon, start_lat = to_wgs(start_utm[0], start_utm[1])
        end_lon, end_lat = to_wgs(end_utm[0], end_utm[1])
        heading = _heading_deg(start_utm, end_utm)
        waypoints.append(
            Waypoint(
                index=idx,
                lat=start_lat,
                lon=start_lon,
                alt_m_wgs84=altitude_wgs84,
                hover_seconds=0.0,
                heading_deg=heading,
                gimbal_action_index=0,
            )
        )
        idx += 1
        waypoints.append(
            Waypoint(
                index=idx,
                lat=end_lat,
                lon=end_lon,
                alt_m_wgs84=altitude_wgs84,
                hover_seconds=0.0,
                heading_deg=heading,
                gimbal_action_index=0,
            )
        )
        idx += 1

    if not waypoints:
        raise ValueError(
            "no waypoints generated from boundary — boundary may be smaller than "
            "the row spacing implied by altitude + FOV + side_overlap"
        )

    # Build geofence: buffered boundary.
    if spec.geofence_buffer_m > 0:
        buffered_utm = utm_polygon.buffer(spec.geofence_buffer_m)
        buffered_wgs = shapely_transform(to_wgs, buffered_utm)
        geofence_geojson_str = json.dumps(buffered_wgs.__geo_interface__)
    else:
        geofence_geojson_str = json.dumps(polygon_wgs.__geo_interface__)

    # Single gimbal action: nadir + interval capture.
    gimbal_actions = (
        GimbalAction(
            index=0,
            pitch_deg=spec.gimbal_pitch_deg,
            yaw_deg=0.0,
            capture_mode=spec.capture_mode,  # type: ignore[arg-type]
        ),
    )

    return Mission(
        mission_id=spec.mission_id,
        tenant_id=spec.tenant_id,
        site_id=spec.site_id,
        target_asset_kind="solar_array",
        waypoints=tuple(waypoints),
        gimbal_actions=gimbal_actions,
        home_lat=spec.home_lat,
        home_lon=spec.home_lon,
        home_alt_m_wgs84=spec.home_alt_m_wgs84,
        flight_speed_m_s=spec.flight_speed_m_s,
        max_altitude_m_agl=min(spec.altitude_m_agl + 20.0, 120.0),
        rtk_required=spec.rtk_required,
        geofence_geojson=geofence_geojson_str,
        created_at_utc=datetime.now(timezone.utc),
    )


__all__ = [
    "SolarArrayMissionSpec",
    "build_solar_array_mission",
    "DEFAULT_GIMBAL_PITCH_DEG",
    "DEFAULT_CAMERA_HFOV_DEG",
    "DEFAULT_INTERVAL_CAPTURE_MODE",
    "DEFAULT_GEOFENCE_BUFFER_M",
]
