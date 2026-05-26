"""
Vendor adapters for the flight-ops layer.

Each adapter under this package implements:

- ``serialize(mission: Mission) -> str`` — converts the vendor-agnostic
  Mission into vendor-format payload (typically JSON).
- ``parse_telemetry(blob: dict) -> TelemetryRecord`` — converts vendor-
  specific telemetry into the canonical TelemetryRecord.

Per ADR-0026, the first adapter is DJI MSDK (``flight_ops.adapters.dji_msdk``).
Skydio + MAVLink (PX4/ArduPilot) adapters are forward work per ADR-0026
§"Forward work".

Adapter versions are tracked in ``flight_ops._version.MODEL_VERSION_REGISTRY``;
downstream code refuses to ship missions / persist telemetry from
``-scaffold`` adapters (publishability gate; mirrors the ML head pattern).
"""

from __future__ import annotations

__all__: list[str] = []
