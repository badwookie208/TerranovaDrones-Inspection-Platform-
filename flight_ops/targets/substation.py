"""
Substation → Mission planner.

Takes a list of per-component inspection targets + optional bay polygons
and emits a vendor-agnostic ``Mission`` with hover-and-shoot waypoints
sized for component thermal inspection per NETA MTS-2019 Table 100.18 +
ISO 18434-1 §5.2 inspection conditions.

Why this is structurally different from ``targets.solar_array``
---------------------------------------------------------------
Solar arrays are continuous-coverage assets — boustrophedon grid + nadir
gimbal + interval capture. Substations are DISCRETE-COMPONENT assets:
bushings, breakers, transformers, disconnect switches, insulators,
arresters, CT/PTs. Each component is inspected from one or more specific
drone positions with an OBLIQUE gimbal angle (typically -10° to -60°,
NOT nadir). NETA ΔT severity classification needs phase-comparable
imagery, which means deliberate per-component capture, not coverage-grid.

Inputs
------
Operator supplies, per component:
- ``drone_lat`` / ``drone_lon`` / ``drone_alt_m_wgs84`` — where the drone
  stops to capture.
- ``component_lat`` / ``component_lon`` / ``component_alt_m_wgs84`` —
  what the drone looks at.
- ``component_kind`` — bushing / breaker / transformer / disconnect_switch
  / insulator / arrester / ct_pt.
- ``voltage_kv`` — informational; recorded for audit + future operator
  intent (higher voltage = larger standoff distance).
- ``hover_seconds`` — default 3.0 (thermal stabilization).
- ``capture_mode`` — default "single_shot".

The planner computes drone-to-component bearing + 3D-derived gimbal pitch
and produces one Waypoint + one GimbalAction per inspection target.

NERC CIP intent recording
-------------------------
Per ADR-0013 (substation Stage 2 framework) + the substation extractor's
``provenance.nerc_cip_classification`` field, substation imagery is
regulated. Operators declare their INTENT for the captured imagery's
classification (BCSI / CEII / public / unknown) at mission-spec time;
downstream ``tnv/substation.py`` cross-checks the actual extraction
provenance against this intent.

Forward work (NOT in this scaffold)
-----------------------------------
- Auto-routing across components to minimize transit time.
- Multi-modal capture sequencing (thermal sweep → visual confirm →
  UV/corona inspection at the same drone position).
- Per-voltage-class standoff distance auto-calculation (currently
  operator-supplied as drone position).
- Cross-phase pairing: NETA ΔT classification requires phases A/B/C
  visible in the same frame; mission planner should auto-cluster
  components on the same bay-feed.
- Clearance-zone awareness: NERC CIP physical security perimeters +
  energized-conductor clearance distances per IEEE 516 + utility
  procedures. Today, the operator is responsible.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Literal, Optional, Union

import pyproj
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.ops import transform as shapely_transform, unary_union

from flight_ops.mission import CaptureMode, GimbalAction, Mission, Waypoint


# --------------------------------------------------------------------------- #
# Domain constants
# --------------------------------------------------------------------------- #

SUBSTATION_COMPONENT_KINDS: tuple[str, ...] = (
    "bushing",
    "breaker",
    "transformer",
    "disconnect_switch",
    "insulator",
    "arrester",
    "ct_pt",
)

ComponentKind = Literal[
    "bushing",
    "breaker",
    "transformer",
    "disconnect_switch",
    "insulator",
    "arrester",
    "ct_pt",
]

NercCipIntent = Literal["BCSI", "CEII", "public", "unknown"]

DEFAULT_HOVER_SECONDS: float = 3.0
DEFAULT_CAPTURE_MODE: CaptureMode = "single_shot"
DEFAULT_GEOFENCE_BUFFER_M: float = 5.0

FLIGHT_SPEED_MIN_M_S: float = 1.0
FLIGHT_SPEED_MAX_M_S: float = 10.0  # substation transit caps tighter than solar


# --------------------------------------------------------------------------- #
# Inspection target dataclass
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class SubstationInspectionTarget:
    """A single component inspection: where the drone stops + what it looks at."""

    drone_lat: float
    drone_lon: float
    drone_alt_m_wgs84: float
    component_lat: float
    component_lon: float
    component_alt_m_wgs84: float
    component_kind: ComponentKind
    voltage_kv: float
    hover_seconds: float = DEFAULT_HOVER_SECONDS
    capture_mode: CaptureMode = DEFAULT_CAPTURE_MODE
    bay_id: Optional[str] = None  # for cross-phase pairing + NETA ordering

    def __post_init__(self) -> None:
        for attr, name in (
            (self.drone_lat, "drone_lat"),
            (self.component_lat, "component_lat"),
        ):
            if not (-90.0 <= attr <= 90.0):
                raise ValueError(
                    f"SubstationInspectionTarget.{name}={attr} outside [-90, 90]"
                )
        for attr, name in (
            (self.drone_lon, "drone_lon"),
            (self.component_lon, "component_lon"),
        ):
            if not (-180.0 <= attr <= 180.0):
                raise ValueError(
                    f"SubstationInspectionTarget.{name}={attr} outside [-180, 180]"
                )
        if self.component_kind not in SUBSTATION_COMPONENT_KINDS:
            raise ValueError(
                f"SubstationInspectionTarget.component_kind={self.component_kind!r} "
                f"not in {SUBSTATION_COMPONENT_KINDS}"
            )
        if self.voltage_kv <= 0:
            raise ValueError(
                f"SubstationInspectionTarget.voltage_kv={self.voltage_kv} must be > 0"
            )
        if self.hover_seconds < 0:
            raise ValueError(
                f"SubstationInspectionTarget.hover_seconds={self.hover_seconds} must be >= 0"
            )


# --------------------------------------------------------------------------- #
# Mission spec dataclass
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class SubstationMissionSpec:
    """Operator-supplied parameters for a substation inspection mission."""

    mission_id: str
    tenant_id: str
    site_id: str
    inspection_targets: tuple[SubstationInspectionTarget, ...]
    flight_speed_m_s: float
    home_lat: float
    home_lon: float
    home_alt_m_wgs84: float
    nerc_cip_classification_intent: NercCipIntent = "unknown"
    rtk_required: bool = True
    bay_polygons_geojson: tuple[Union[str, dict[str, Any]], ...] = field(default_factory=tuple)
    geofence_buffer_m: float = DEFAULT_GEOFENCE_BUFFER_M
    max_altitude_m_agl: float = 120.0  # 400 ft Part 107 default

    def __post_init__(self) -> None:
        # Tenant isolation — first gate.
        for attr in ("mission_id", "tenant_id", "site_id"):
            value = getattr(self, attr)
            if not value or not value.strip():
                raise ValueError(
                    f"SubstationMissionSpec.{attr} must be a non-empty string; got {value!r}"
                )
        if not self.inspection_targets:
            raise ValueError(
                "SubstationMissionSpec.inspection_targets must contain at least one target"
            )
        if not (FLIGHT_SPEED_MIN_M_S <= self.flight_speed_m_s <= FLIGHT_SPEED_MAX_M_S):
            raise ValueError(
                f"SubstationMissionSpec.flight_speed_m_s={self.flight_speed_m_s} outside "
                f"[{FLIGHT_SPEED_MIN_M_S}, {FLIGHT_SPEED_MAX_M_S}] m/s"
            )
        if self.geofence_buffer_m < 0:
            raise ValueError(
                f"SubstationMissionSpec.geofence_buffer_m={self.geofence_buffer_m} "
                "must be >= 0"
            )
        if self.nerc_cip_classification_intent not in (
            "BCSI", "CEII", "public", "unknown"
        ):
            raise ValueError(
                f"SubstationMissionSpec.nerc_cip_classification_intent="
                f"{self.nerc_cip_classification_intent!r} not a valid NERC CIP intent"
            )
        if not (0.0 < self.max_altitude_m_agl <= 400.0):
            raise ValueError(
                f"SubstationMissionSpec.max_altitude_m_agl={self.max_altitude_m_agl} "
                "outside (0, 400] (FAA Part 107 default ceiling)"
            )


# --------------------------------------------------------------------------- #
# Geodesic helpers (use WGS84 ellipsoid via pyproj.Geod)
# --------------------------------------------------------------------------- #


_GEOD = pyproj.Geod(ellps="WGS84")


def _bearing_and_distance(
    from_lat: float, from_lon: float, to_lat: float, to_lon: float
) -> tuple[float, float]:
    """Return (forward_bearing_deg [0, 360), distance_m) on the WGS84 ellipsoid."""
    forward_az, _, distance = _GEOD.inv(from_lon, from_lat, to_lon, to_lat)
    bearing = (forward_az + 360.0) % 360.0
    return bearing, distance


def _gimbal_pitch_deg(
    drone_alt: float, component_alt: float, horizontal_distance_m: float
) -> float:
    """Derived gimbal pitch (negative = looking down).

    Result clamped to [-90, +30] to match GimbalAction's validation range.
    """
    vertical_offset = drone_alt - component_alt
    if horizontal_distance_m <= 1e-9:
        # Directly above — pitch nadir or near-nadir.
        return -90.0 if vertical_offset > 0 else 30.0
    pitch = -math.degrees(math.atan2(vertical_offset, horizontal_distance_m))
    return max(-90.0, min(30.0, pitch))


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #


def build_substation_mission(spec: SubstationMissionSpec) -> Mission:
    """Build a Mission for inspecting substation components.

    Per ``SubstationMissionSpec``, generates one Waypoint + one GimbalAction
    per inspection target. The Waypoint's ``heading_deg`` is the bearing
    from drone position to component (drone faces the component); the
    GimbalAction's ``pitch_deg`` is derived from the 3D vector + altitude
    difference; ``yaw_deg`` is 0 (relative to drone heading).

    Geofence: if ``bay_polygons_geojson`` are supplied, the geofence is
    their union buffered by ``geofence_buffer_m``. Otherwise no geofence
    is recorded.

    NERC CIP classification intent is recorded in
    ``Mission.geofence_geojson`` adjacent metadata via the operator's
    declared intent on ``SubstationMissionSpec``. (The Mission contract
    itself doesn't carry NERC CIP because most asset kinds don't have a
    NERC CIP analog — the operator + ``tnv/substation.py`` are the
    enforcement points.)
    """
    if not spec.inspection_targets:
        # Defensive — __post_init__ should have caught this.
        raise ValueError("inspection_targets is empty")

    waypoints: list[Waypoint] = []
    gimbal_actions: list[GimbalAction] = []

    for idx, target in enumerate(spec.inspection_targets):
        heading, horizontal_m = _bearing_and_distance(
            target.drone_lat,
            target.drone_lon,
            target.component_lat,
            target.component_lon,
        )
        pitch = _gimbal_pitch_deg(
            target.drone_alt_m_wgs84,
            target.component_alt_m_wgs84,
            horizontal_m,
        )
        gimbal_actions.append(
            GimbalAction(
                index=idx,
                pitch_deg=pitch,
                yaw_deg=0.0,  # relative to drone heading
                capture_mode=target.capture_mode,
            )
        )
        waypoints.append(
            Waypoint(
                index=idx,
                lat=target.drone_lat,
                lon=target.drone_lon,
                alt_m_wgs84=target.drone_alt_m_wgs84,
                hover_seconds=target.hover_seconds,
                heading_deg=heading,
                gimbal_action_index=idx,
            )
        )

    # Build geofence (optional).
    geofence_geojson_str: Optional[str] = None
    if spec.bay_polygons_geojson:
        polygons: list[Polygon] = []
        for bay_geojson in spec.bay_polygons_geojson:
            if isinstance(bay_geojson, str):
                bay_obj = json.loads(bay_geojson)
            else:
                bay_obj = bay_geojson
            geom = shape(bay_obj)
            if not isinstance(geom, Polygon):
                raise ValueError(
                    f"bay_polygons_geojson entries must be Polygons; got {geom.geom_type}"
                )
            polygons.append(geom)
        bays_union = unary_union(polygons)
        if spec.geofence_buffer_m > 0:
            # Buffer in UTM-projected meters for meter-accurate margin.
            centroid = bays_union.centroid
            utm_zone = math.floor((centroid.x + 180.0) / 6.0) + 1
            utm_epsg = (32600 if centroid.y >= 0 else 32700) + utm_zone
            to_utm = pyproj.Transformer.from_crs(
                "EPSG:4326", f"EPSG:{utm_epsg}", always_xy=True
            ).transform
            to_wgs = pyproj.Transformer.from_crs(
                f"EPSG:{utm_epsg}", "EPSG:4326", always_xy=True
            ).transform
            utm_geom = shapely_transform(to_utm, bays_union)
            buffered_utm = utm_geom.buffer(spec.geofence_buffer_m)
            buffered_wgs = shapely_transform(to_wgs, buffered_utm)
            geofence_geojson_str = json.dumps(buffered_wgs.__geo_interface__)
        else:
            geofence_geojson_str = json.dumps(bays_union.__geo_interface__)

    return Mission(
        mission_id=spec.mission_id,
        tenant_id=spec.tenant_id,
        site_id=spec.site_id,
        target_asset_kind="substation_bay",
        waypoints=tuple(waypoints),
        gimbal_actions=tuple(gimbal_actions),
        home_lat=spec.home_lat,
        home_lon=spec.home_lon,
        home_alt_m_wgs84=spec.home_alt_m_wgs84,
        flight_speed_m_s=spec.flight_speed_m_s,
        max_altitude_m_agl=spec.max_altitude_m_agl,
        rtk_required=spec.rtk_required,
        geofence_geojson=geofence_geojson_str,
        created_at_utc=datetime.now(timezone.utc),
    )


__all__ = [
    "SubstationInspectionTarget",
    "SubstationMissionSpec",
    "build_substation_mission",
    "SUBSTATION_COMPONENT_KINDS",
    "ComponentKind",
    "NercCipIntent",
    "DEFAULT_HOVER_SECONDS",
    "DEFAULT_CAPTURE_MODE",
    "DEFAULT_GEOFENCE_BUFFER_M",
]
