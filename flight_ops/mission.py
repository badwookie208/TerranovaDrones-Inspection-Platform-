"""
Vendor-agnostic mission contract for the flight-ops layer.

Per ADR-0026, this module is the *only* place ``flight_ops`` consumers (the
asset-driven mission planners under ``flight_ops/targets/`` and the vendor
adapters under ``flight_ops/adapters/``) should import mission types from.
Field names, units, and semantics here are stable; changes are breaking.

Why a single Mission type across multiple vendor adapters
---------------------------------------------------------
DJI MSDK, Skydio, MAVLink/PX4, and ArduPilot are all physically different
flight stacks. Operators authoring asset-driven mission planners (solar
arrays → mission; substation bays → mission) should NOT have to care which
vendor the operator deploys with. The Mission dataclass is the canonical
intermediate representation; vendor adapters consume it and emit
vendor-format payloads.

Tenant isolation
----------------
``Mission.__post_init__`` enforces non-empty ``tenant_id`` / ``mission_id``
/ ``site_id`` per the platform's working agreement #2. Same pattern as
``MethaneDetection``, ``SolarDetection``, ``SubstationDetection``,
``AgricultureDetection``. Tenant isolation is the FIRST gate; everything
else downstream depends on it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional


CaptureMode = Literal["none", "single_shot", "interval_2s", "interval_5s", "video"]


class FlightSpeed(str, Enum):
    """Discrete flight-speed bands.

    Continuous m/s is preserved as a separate Mission field; the enum is
    the operator-facing band used for mission planning + UI display.
    """

    SLOW_2MS = "slow_2ms"
    NORMAL_5MS = "normal_5ms"
    FAST_8MS = "fast_8ms"


@dataclass(frozen=True)
class GimbalAction:
    """A single gimbal pose + capture action at a waypoint.

    Indexed separately from waypoints so a single GimbalAction can be
    referenced by multiple Waypoints (common for grid-pattern inspections
    where the gimbal stays at the same pitch across rows).
    """

    index: int
    pitch_deg: float  # -90 (straight down) to +30 (above horizon)
    yaw_deg: float  # 0-360 relative to drone heading
    capture_mode: CaptureMode

    def __post_init__(self) -> None:
        if not (-90.0 <= self.pitch_deg <= 30.0):
            raise ValueError(
                f"GimbalAction.pitch_deg={self.pitch_deg} outside [-90, 30] range"
            )
        if not (0.0 <= self.yaw_deg < 360.0):
            raise ValueError(
                f"GimbalAction.yaw_deg={self.yaw_deg} outside [0, 360) range"
            )


@dataclass(frozen=True)
class Waypoint:
    """A single point on the flight path."""

    index: int
    lat: float
    lon: float
    alt_m_wgs84: float  # height above WGS84 ellipsoid
    hover_seconds: float  # 0 = no hover
    heading_deg: float  # 0-360 from true north
    gimbal_action_index: Optional[int] = None  # references Mission.gimbal_actions

    def __post_init__(self) -> None:
        if not (-90.0 <= self.lat <= 90.0):
            raise ValueError(f"Waypoint.lat={self.lat} outside [-90, 90]")
        if not (-180.0 <= self.lon <= 180.0):
            raise ValueError(f"Waypoint.lon={self.lon} outside [-180, 180]")
        if self.hover_seconds < 0:
            raise ValueError(f"Waypoint.hover_seconds={self.hover_seconds} must be >= 0")
        if not (0.0 <= self.heading_deg < 360.0):
            raise ValueError(
                f"Waypoint.heading_deg={self.heading_deg} outside [0, 360)"
            )


@dataclass(frozen=True)
class Mission:
    """Vendor-agnostic mission specification.

    Consumed by ``flight_ops.adapters.<vendor>`` exporters to produce
    vendor-format mission payloads. Authored by either operator hand
    (manual missions) or by ``flight_ops.targets.<asset_kind>`` planners
    (asset-driven missions).
    """

    mission_id: str
    tenant_id: str
    site_id: str
    target_asset_kind: Literal[
        "solar_array", "substation_bay", "pipeline_segment", "field_boundary", "manual"
    ]
    waypoints: tuple[Waypoint, ...]
    gimbal_actions: tuple[GimbalAction, ...]
    home_lat: float
    home_lon: float
    home_alt_m_wgs84: float
    flight_speed_m_s: float  # continuous m/s; FlightSpeed enum is the UI band
    max_altitude_m_agl: float  # geofence ceiling
    rtk_required: bool
    geofence_geojson: Optional[str] = None  # GeoJSON Polygon or MultiPolygon
    created_at_utc: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    def __post_init__(self) -> None:
        # Tenant isolation — working agreement #2 — FIRST gate.
        for attr in ("mission_id", "tenant_id", "site_id"):
            value = getattr(self, attr)
            if not value or not value.strip():
                raise ValueError(
                    f"Mission.{attr} must be a non-empty string; got {value!r}"
                )
        # Geofence
        if not (0.0 < self.max_altitude_m_agl <= 400.0):
            raise ValueError(
                f"Mission.max_altitude_m_agl={self.max_altitude_m_agl} outside (0, 400] "
                "(400 ft AGL is the FAA Part 107 default ceiling; jurisdictional "
                "variations are operator-side and not auto-enforced here)"
            )
        if self.flight_speed_m_s <= 0:
            raise ValueError(
                f"Mission.flight_speed_m_s={self.flight_speed_m_s} must be positive"
            )
        # Waypoint cross-reference consistency
        gimbal_indices = {ga.index for ga in self.gimbal_actions}
        for wp in self.waypoints:
            if wp.gimbal_action_index is not None and wp.gimbal_action_index not in gimbal_indices:
                raise ValueError(
                    f"Waypoint[{wp.index}].gimbal_action_index={wp.gimbal_action_index} "
                    f"references unknown gimbal action"
                )

    def to_dict(self) -> dict[str, Any]:
        """JSON-serializable dict; used by vendor adapters as the input shape."""
        return {
            "mission_id": self.mission_id,
            "tenant_id": self.tenant_id,
            "site_id": self.site_id,
            "target_asset_kind": self.target_asset_kind,
            "waypoints": [
                {
                    "index": w.index,
                    "lat": w.lat,
                    "lon": w.lon,
                    "alt_m_wgs84": w.alt_m_wgs84,
                    "hover_seconds": w.hover_seconds,
                    "heading_deg": w.heading_deg,
                    "gimbal_action_index": w.gimbal_action_index,
                }
                for w in self.waypoints
            ],
            "gimbal_actions": [
                {
                    "index": g.index,
                    "pitch_deg": g.pitch_deg,
                    "yaw_deg": g.yaw_deg,
                    "capture_mode": g.capture_mode,
                }
                for g in self.gimbal_actions
            ],
            "home_lat": self.home_lat,
            "home_lon": self.home_lon,
            "home_alt_m_wgs84": self.home_alt_m_wgs84,
            "flight_speed_m_s": self.flight_speed_m_s,
            "max_altitude_m_agl": self.max_altitude_m_agl,
            "rtk_required": self.rtk_required,
            "geofence_geojson": self.geofence_geojson,
            "created_at_utc": self.created_at_utc.isoformat(),
        }


__all__ = ["Mission", "Waypoint", "GimbalAction", "FlightSpeed", "CaptureMode"]
