"""
Vendor-agnostic flight-ops layer.

Per ADR-0026 (2026-06-22), this package is the platform's flight-ops
abstraction. It defines the canonical Mission + Telemetry contracts
consumed by vendor adapters (``flight_ops.adapters.*``) and produced by
asset-driven mission planners (``flight_ops.targets.*``; forward work
per ADR-0026 §"Forward work").

Per ADR-0025 (platform-focus strategic pivot), this module serves the
two IN-FOCUS domains (solar + substation). Methane + agriculture are in
stewardship mode; future flight-ops integration for those domains would
follow ADR-0025 supersession.
"""

from __future__ import annotations

from flight_ops._version import MODEL_VERSION_REGISTRY, AdapterVersion
from flight_ops.mission import (
    CaptureMode,
    FlightSpeed,
    GimbalAction,
    Mission,
    Waypoint,
)
from flight_ops.telemetry import RtkFix, TelemetryRecord

__all__ = [
    "AdapterVersion",
    "CaptureMode",
    "FlightSpeed",
    "GimbalAction",
    "Mission",
    "MODEL_VERSION_REGISTRY",
    "RtkFix",
    "TelemetryRecord",
    "Waypoint",
]
