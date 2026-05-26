from __future__ import annotations

"""
Vendor-adapter version registry for the flight-ops layer.

Naming convention
-----------------
``<name>-<semver>-<stage>`` — identical to the ML head registries
(``ml.inference.oil_gas.methane._version``,
``ml.inference.solar.thermal._version``,
``ml.inference.substation._version``,
``ml.inference.agriculture._version``). ``stage`` is one of:

- ``scaffold``  — no real serialization; raises NotImplementedError; cannot
                  ship mission specs to drones.
- ``candidate`` — serialize() produces vendor-format JSON; tested against
                  vendor emulator / simulator; no real flight execution.
- ``shadow``    — real flight execution against vendor hardware;
                  observed-only (no customer deliverable depends on output).
- ``prod``      — customer-deliverable-grade; multi-drone-unit field-tested
                  across multiple jurisdictions.

Per ADR-0026 §"Vendor adapter registry pattern", future ``tnv/flight_ops.py``
will enforce: refuse to upload missions or persist telemetry from
``-scaffold`` adapters. Same publishability discipline as the ML domain
heads.

AdapterVersion reuse vs duplication
-----------------------------------
We **duplicate** the six-line ``AdapterVersion`` NamedTuple from the ML
registries' ``ModelVersion`` rather than importing. ``flight_ops`` is a
sibling package under the repo root — no silent cross-package import
dependency. The cost is six lines of duplication; the benefit is package-
level isolation. Same trade made across all four ML domain registries.
"""

from typing import NamedTuple


class AdapterVersion(NamedTuple):
    """Structured vendor-adapter version identifier.

    Attributes
    ----------
    name:
        Module-style adapter name (e.g. ``"dji_msdk_exporter"``).
    semver:
        Semantic version string (e.g. ``"0.1.0"``). Major bumps signal
        breaking output-schema changes; minor bumps signal new vendor SDK
        version support or new mission feature support; patch bumps signal
        bug-fix-only changes.
    stage:
        One of ``"scaffold"``, ``"candidate"``, ``"shadow"``, ``"prod"``.
        Downstream publishability gates key off this attribute.
    """

    name: str
    semver: str
    stage: str

    def __str__(self) -> str:
        return f"{self.name}-{self.semver}-{self.stage}"


MODEL_VERSION_REGISTRY: dict[str, AdapterVersion] = {
    # DJI MSDK adapter — scaffold. Per ADR-0026, the head of this row will
    # stay at ``-scaffold`` until DjiMsdkExporter.serialize() produces real
    # MSDK V5 WaypointMissionV2 JSON validated against the vendor emulator.
    # Candidate advancement requires either (a) a companion Android/iOS
    # mobile app integration that exercises real MSDK calls against the
    # adapter's output, OR (b) DJI Cloud API REST integration that uploads
    # the adapter's output to Hub-managed drones for execution.
    "dji_msdk": AdapterVersion("dji_msdk_exporter", "0.1.0", "scaffold"),
    # Skydio adapter — scaffold. Per ADR-0026, second vendor adapter under
    # the same framework. Structurally simpler integration than DJI: the
    # Skydio Cloud API is REST-able directly from Python (no Android/iOS
    # mobile-app layer required). Candidate advancement requires (a) an
    # operator-side Skydio Cloud API key with mission-upload scope, AND
    # (b) per-tenant DPA covering data residency for telemetry / flight
    # logs / captured media. Cost-gated by Skydio Enterprise subscription.
    "skydio": AdapterVersion("skydio_exporter", "0.1.0", "scaffold"),
    # MAVLink adapter — scaffold. Per ADR-0026, third vendor adapter
    # covering an OPEN PROTOCOL rather than a single vendor. MAVLink
    # spans PX4 + ArduPilot flight stacks (the two dominant open-source
    # autopilots) plus many commercial autopilots that implement the
    # MAVLink protocol. Python integration via pymavlink (BSD/LGPL) or
    # dronekit-python (Apache 2.0) at candidate stage. Candidate
    # advancement requires explicit PX4-vs-ArduPilot dialect selection
    # (mission item semantics differ; e.g. MAV_CMD_DO_DIGICAM_CONTROL
    # vs MAV_CMD_IMAGE_START_CAPTURE) and a telemetry-link choice (UDP /
    # serial / TCP).
    "mavlink": AdapterVersion("mavlink_exporter", "0.1.0", "scaffold"),
}


__all__ = ["MODEL_VERSION_REGISTRY", "AdapterVersion"]
