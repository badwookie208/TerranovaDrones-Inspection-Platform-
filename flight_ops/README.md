# `flight_ops/` — vendor-agnostic flight-ops layer

First commit of the platform's flight-ops module. Lands the canonical Mission + Telemetry contracts + the first vendor adapter scaffold (DJI MSDK). Per ADR-0026.

## Why this module exists

Per ADR-0025 (platform-focus strategic pivot, 2026-06-21), solar + substation are the platform's two IN-FOCUS domains. Both depend on getting drones to fly the right inspection pattern over the right asset. This module is the abstraction layer between asset-driven mission planning and vendor-specific drone SDKs.

## Layout

```
flight_ops/
  __init__.py                 — Mission, Waypoint, GimbalAction, TelemetryRecord, MODEL_VERSION_REGISTRY
  _version.py                 — vendor adapter version registry (AdapterVersion NamedTuple)
  mission.py                  — Mission, Waypoint, GimbalAction, FlightSpeed enum
  telemetry.py                — TelemetryRecord, RtkFix
  adapters/
    __init__.py
    dji_msdk.py               — DjiMsdkExporter; SCAFFOLD; raises NotImplementedError
  README.md                   — this file
```

## Stages

Same `scaffold → candidate → shadow → prod` ladder as the ML domain heads. Currently `dji_msdk_exporter-0.1.0-scaffold`. See `_version.py` for the canonical registry.

## Why Python can't link DJI MSDK directly

DJI MSDK is Android (Java/Kotlin) + iOS (Swift) only. The scaffold defines the JSON contract a future companion mobile app (or DJI Cloud API REST integration) consumes. Per ADR-0026 §"Forward work", candidate-stage advancement requires either path to materialize.

## Tenant isolation

`Mission.__post_init__` and `TelemetryRecord.__post_init__` enforce non-empty `tenant_id` / `mission_id` / `site_id`. Same gate as the ML domain records. Working agreement #2 from `CLAUDE.md`.

## Forward work (per ADR-0026)

- `flight_ops/targets/solar_array.py` + `flight_ops/targets/substation.py` — asset-driven mission planners
- `flight_ops/geofence.py` — point-in-polygon + LAANC airspace checks
- `flight_ops/adapters/skydio.py` + `flight_ops/adapters/mavlink.py` — additional vendor adapters
- `DjiMsdkExporter.serialize()` real implementation — produces MSDK V5 WaypointMissionV2 JSON
- Companion mobile app or DJI Cloud API integration — operator-side
- `tnv/flight_ops.py` — publishability gate enforcement

## Cross-references

- ADR-0025 (`docs/adr/ADR-0025-platform-focus-solar-substation.md`) — the strategic pivot that names this work as Priority 1.
- ADR-0026 (`docs/adr/ADR-0026-flight-ops-module-scaffold-dji-msdk.md`) — this module's adoption ADR.
- ADR-0008 (`docs/adr/ADR-0008-methane-real-data-adoption-framework.md`) — sibling precedent for vendor-agnostic contracts.
- CLAUDE.md `flight-ops` agent definition.
