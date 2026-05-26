"""
Vendor-agnostic telemetry contract for the flight-ops layer.

Per ADR-0026, vendor adapters parse vendor-specific telemetry payloads
into ``TelemetryRecord`` instances. Downstream platform code (mission
review UI; per-flight audit; per-detection geolocation) consumes
``TelemetryRecord`` and does NOT know which vendor produced the data.

Vendor-specific extras
----------------------
``TelemetryRecord.vendor_telemetry_blob`` carries vendor-specific fields
that don't have a canonical platform representation. Examples: DJI MSDK's
``aircraft_flight_mode``, Skydio's ``obstacle_detection_status``, MAVLink's
``GLOBAL_POSITION_INT.relative_alt``. The blob is opaque to platform code
but preserved for vendor-side debugging + provenance.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Optional


RtkFix = Literal["none", "single", "float", "fixed"]


@dataclass(frozen=True)
class TelemetryRecord:
    """A single telemetry sample from a drone during mission execution."""

    tenant_id: str
    mission_id: str
    site_id: str
    timestamp_utc: datetime
    lat: float
    lon: float
    alt_m_wgs84: float
    battery_percent: float  # 0-100
    rtk_fix: RtkFix
    gps_satellites: int
    gimbal_pitch_deg: Optional[float] = None
    gimbal_yaw_deg: Optional[float] = None
    vendor_telemetry_blob: Optional[dict[str, Any]] = None

    def __post_init__(self) -> None:
        # Tenant isolation — same gate as Mission + the ML domain records.
        for attr in ("mission_id", "tenant_id", "site_id"):
            value = getattr(self, attr)
            if not value or not value.strip():
                raise ValueError(
                    f"TelemetryRecord.{attr} must be a non-empty string; got {value!r}"
                )
        if not (-90.0 <= self.lat <= 90.0):
            raise ValueError(f"TelemetryRecord.lat={self.lat} outside [-90, 90]")
        if not (-180.0 <= self.lon <= 180.0):
            raise ValueError(f"TelemetryRecord.lon={self.lon} outside [-180, 180]")
        if not (0.0 <= self.battery_percent <= 100.0):
            raise ValueError(
                f"TelemetryRecord.battery_percent={self.battery_percent} outside [0, 100]"
            )
        if self.gps_satellites < 0:
            raise ValueError(
                f"TelemetryRecord.gps_satellites={self.gps_satellites} must be >= 0"
            )


__all__ = ["TelemetryRecord", "RtkFix"]
