"""
Skydio vendor adapter — scaffold per ADR-0026.

Structurally simpler than DJI MSDK: the Skydio Cloud API is REST-able
directly from Python (no Android/iOS mobile-app shim required). At
candidate-stage advancement, ``serialize()`` will produce a JSON mission
payload consumable by Skydio's Cloud API ``/v0/mission`` endpoint (or the
current equivalent); ``parse_telemetry()`` will consume the Cloud API's
real-time telemetry stream.

Why this scaffold still raises NotImplementedError
--------------------------------------------------
The Skydio Cloud API is gated behind Skydio Enterprise subscription +
per-tenant DPA covering data residency for telemetry / flight logs /
captured media. The platform does NOT have an API key at scaffold stage;
the scaffold defines the contract.

Stage
-----
Scaffold. ``serialize()`` and ``parse_telemetry()`` raise NotImplementedError.

Candidate advancement requires:
- Operator IT lead onboards a Skydio Enterprise subscription with the
  Cloud API mission-upload scope enabled.
- Per-tenant DPA in place covering data residency requirements.
- Real mission-upload tested against a Skydio drone unit (or the Skydio
  emulator, if available at that integration time).

Skydio-specific notes (informational)
-------------------------------------
- Skydio missions support "autonomy skills" (e.g., Track, Orbit, Inspect)
  in addition to waypoint missions. The vendor-agnostic Mission contract
  (``flight_ops.mission.Mission``) maps cleanly onto waypoint missions;
  skill-based execution is a forward-work extension (analogous to DJI's
  ``WaypointActionV2`` action types).
- Skydio drones autonomously avoid obstacles; the geofence + LAANC
  validators in ``flight_ops.geofence`` remain operator-side gates,
  independent of vendor obstacle-avoidance capabilities.
"""

from __future__ import annotations

from typing import Any

from flight_ops._version import MODEL_VERSION_REGISTRY, AdapterVersion
from flight_ops.mission import Mission
from flight_ops.telemetry import TelemetryRecord


class SkydioExporter:
    """Vendor adapter for Skydio Cloud API mission upload + telemetry parsing.

    Operator declares ``vendor_sdk_version`` at construction time (e.g.
    ``"CloudAPI v0"`` or the current Skydio Cloud API version); recorded
    for audit. Currently scaffolded — see module docstring + ADR-0026.

    Parameters
    ----------
    vendor_sdk_version:
        Skydio Cloud API version string (e.g. ``"CloudAPI v0"``).
        Recorded for audit trail; not validated at scaffold stage.
    """

    REGISTRY_KEY: str = "skydio"

    def __init__(self, *, vendor_sdk_version: str) -> None:
        if not vendor_sdk_version or not vendor_sdk_version.strip():
            raise ValueError(
                "SkydioExporter.vendor_sdk_version must be a non-empty string"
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
        """Convert a Mission into Skydio Cloud API mission-payload JSON.

        Scaffold stage: not implemented. Per ADR-0026 §"Forward work",
        candidate-stage advancement requires operator-side Skydio
        Enterprise subscription + per-tenant DPA execution.

        Raises
        ------
        TypeError
            If mission is not a Mission instance.
        NotImplementedError
            After input validation. Operator-readable message points at
            ADR-0026 + candidate-stage advancement requirements.
        """
        # Pre-validation per the scaffold-pre-validation discipline
        # (candidate-promotion-checklist §Code; reviewer-agent 2026-06-30 M3).
        if not isinstance(mission, Mission):
            raise TypeError(
                f"SkydioExporter.serialize.mission must be a Mission instance; "
                f"got {type(mission).__name__}"
            )
        raise NotImplementedError(
            "SkydioExporter.serialize() is not implemented at the scaffold "
            "stage. Per ADR-0026, candidate-stage advancement requires an "
            "operator-side Skydio Enterprise subscription with Cloud API "
            "mission-upload scope + per-tenant DPA covering data residency. "
            f"Current adapter version: {self.adapter_version_str}. See "
            "docs/adr/ADR-0026-flight-ops-module-scaffold-dji-msdk.md "
            "§'Forward work' for the migration plan."
        )

    def parse_telemetry(self, blob: dict[str, Any]) -> TelemetryRecord:
        """Convert a Skydio Cloud API telemetry payload into a TelemetryRecord.

        Scaffold stage: not implemented. Per ADR-0026, real Skydio Cloud
        API telemetry samples are required to validate the parsing —
        cost-gated on Enterprise subscription.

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
                f"SkydioExporter.parse_telemetry.blob must be a dict; "
                f"got {type(blob).__name__}"
            )
        raise NotImplementedError(
            "SkydioExporter.parse_telemetry() is not implemented at the "
            "scaffold stage. Per ADR-0026, real Skydio Cloud API telemetry "
            "samples are required to validate parsing. Current adapter "
            f"version: {self.adapter_version_str}."
        )


__all__ = ["SkydioExporter"]
