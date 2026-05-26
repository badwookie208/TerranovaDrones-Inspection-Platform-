"""
MAVLink vendor adapter — scaffold per ADR-0026.

Structurally distinct from DJI MSDK + Skydio: MAVLink is an OPEN PROTOCOL,
not a single vendor's SDK. It covers PX4 + ArduPilot (the two dominant
open-source autopilots) plus many commercial autopilots that implement
the protocol. At candidate-stage advancement, ``serialize()`` will produce
a payload consumable by either:

- The QGroundControl ``.plan`` mission file format (operator hand-uploads
  via QGC; suitable for one-off missions), OR
- A live MAVLink mission upload over a telemetry link (pymavlink-based;
  suitable for fleet operation), OR
- The MAVLink REST API exposed by some ground control stations.

Why this scaffold raises NotImplementedError
--------------------------------------------
Real MAVLink integration requires explicit per-deployment choices:

1. **Dialect selection**: PX4 vs ArduPilot. Mission item semantics differ
   (e.g. ``MAV_CMD_DO_DIGICAM_CONTROL`` vs ``MAV_CMD_IMAGE_START_CAPTURE``;
   altitude frame semantics; ``MAV_CMD_NAV_WAYPOINT`` parameter
   interpretation). The selection ADR (forward work; not in scaffold)
   picks one.
2. **Library selection**: pymavlink (BSD/LGPL; minimal, low-level) vs
   dronekit-python (Apache 2.0; higher-level, somewhat dormant
   2023-onward). The selection ADR picks one.
3. **Telemetry link**: UDP / serial / TCP. Operator-side configuration.
4. **Autopilot target**: a specific PX4 or ArduPilot version + companion
   computer + telemetry link must exist for integration tests to run.

Stage
-----
Scaffold. ``serialize()`` and ``parse_telemetry()`` raise NotImplementedError.

MAVLink-specific notes (informational)
--------------------------------------
- The vendor-agnostic Mission contract (``flight_ops.mission.Mission``)
  maps cleanly onto MAVLink ``MAV_CMD_NAV_WAYPOINT`` sequences with
  ``MAV_CMD_DO_MOUNT_CONTROL`` (or dialect-equivalent) for gimbal
  actions.
- Unlike DJI Cloud API + Skydio Cloud API, MAVLink missions are typically
  PRE-UPLOADED to the autopilot before flight; in-flight reroute requires
  active MAVLink connection.
- Geofence + LAANC validators in ``flight_ops.geofence`` apply identically
  to MAVLink-flown drones; vendor obstacle avoidance is autopilot-side
  (and varies by airframe).
"""

from __future__ import annotations

from typing import Any

from flight_ops._version import MODEL_VERSION_REGISTRY, AdapterVersion
from flight_ops.mission import Mission
from flight_ops.telemetry import TelemetryRecord


class MavlinkExporter:
    """Vendor adapter for MAVLink-protocol mission upload + telemetry parsing.

    Operator declares ``vendor_sdk_version`` at construction time. This
    string should encode the dialect + library + autopilot version
    (e.g. ``"PX4 v1.14 / pymavlink"``, ``"ArduPilot v4.5 / dronekit"``,
    ``"QGC plan v1"``). Recorded for audit. Currently scaffolded — see
    module docstring + ADR-0026.

    Parameters
    ----------
    vendor_sdk_version:
        Dialect + library + autopilot identifier (e.g.
        ``"PX4 v1.14 / pymavlink"``). Recorded for audit trail; not
        validated at scaffold stage.
    """

    REGISTRY_KEY: str = "mavlink"

    def __init__(self, *, vendor_sdk_version: str) -> None:
        if not vendor_sdk_version or not vendor_sdk_version.strip():
            raise ValueError(
                "MavlinkExporter.vendor_sdk_version must be a non-empty string"
            )
        self.vendor_sdk_version = vendor_sdk_version
        self._adapter_version: AdapterVersion = MODEL_VERSION_REGISTRY[self.REGISTRY_KEY]

    @property
    def adapter_version(self) -> AdapterVersion:
        """The structured AdapterVersion for this exporter from the registry."""
        return self._adapter_version

    @property
    def adapter_version_str(self) -> str:
        """The canonical ``<name>-<semver>-<stage>`` string for audit logs."""
        return str(self._adapter_version)

    def serialize(self, mission: Mission) -> str:
        """Convert a Mission into a MAVLink-format payload.

        Scaffold stage: not implemented. Per ADR-0026 §"Forward work",
        candidate-stage advancement requires explicit dialect selection
        (PX4 vs ArduPilot) + library selection (pymavlink vs dronekit) +
        telemetry-link configuration.

        Raises
        ------
        TypeError
            If mission is not a Mission instance.
        NotImplementedError
            After input validation. Operator-readable message points at
            ADR-0026 + candidate-stage dialect-selection requirements.
        """
        # Pre-validation per the scaffold-pre-validation discipline
        # (candidate-promotion-checklist §Code; reviewer-agent 2026-06-30 M3).
        if not isinstance(mission, Mission):
            raise TypeError(
                f"MavlinkExporter.serialize.mission must be a Mission instance; "
                f"got {type(mission).__name__}"
            )
        raise NotImplementedError(
            "MavlinkExporter.serialize() is not implemented at the scaffold "
            "stage. Per ADR-0026, candidate-stage advancement requires "
            "explicit dialect selection (PX4 vs ArduPilot — mission item "
            "semantics differ) + library selection (pymavlink vs dronekit) "
            "+ telemetry-link configuration (UDP/serial/TCP). Current "
            f"adapter version: {self.adapter_version_str}. See "
            "docs/adr/ADR-0026-flight-ops-module-scaffold-dji-msdk.md "
            "§'Forward work' for the migration plan."
        )

    def parse_telemetry(self, blob: dict[str, Any]) -> TelemetryRecord:
        """Convert a MAVLink telemetry payload into a TelemetryRecord.

        Scaffold stage: not implemented. Per ADR-0026, real MAVLink
        telemetry samples (typically via pymavlink ``mavutil`` connection)
        are required to validate the parsing — operator-side autopilot
        + telemetry-link prerequisites.

        Raises
        ------
        TypeError
            If blob is not a dict.
        NotImplementedError
            After input validation. Operator-readable message points at
            ADR-0026.
        """
        # Pre-validation per the scaffold-pre-validation discipline.
        if not isinstance(blob, dict):
            raise TypeError(
                f"MavlinkExporter.parse_telemetry.blob must be a dict; "
                f"got {type(blob).__name__}"
            )
        raise NotImplementedError(
            "MavlinkExporter.parse_telemetry() is not implemented at the "
            "scaffold stage. Per ADR-0026, real MAVLink telemetry samples "
            "(via pymavlink mavutil connection or equivalent) are required "
            "to validate parsing. Dialect-specific message structure "
            "(GLOBAL_POSITION_INT vs ALTITUDE vs SCALED_PRESSURE) must be "
            f"reconciled at integration time. Current adapter version: "
            f"{self.adapter_version_str}."
        )


__all__ = ["MavlinkExporter"]
