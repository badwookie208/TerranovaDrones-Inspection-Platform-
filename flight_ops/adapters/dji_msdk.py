"""
DJI MSDK vendor adapter — scaffold per ADR-0026.

DJI Mobile SDK (MSDK) is Android (Java/Kotlin) + iOS (Swift) only. Python
cannot link MSDK directly. This adapter's role is to produce a JSON
mission payload that a future companion Android/iOS app (or DJI Cloud API
REST upload) consumes.

Stage
-----
Scaffold. ``serialize()`` and ``parse_telemetry()`` raise NotImplementedError.

Candidate advancement requires either:
- A companion Android/iOS mobile app integration that exercises real MSDK
  calls against the adapter's output (and submits to the vendor emulator
  in CI), OR
- DJI Cloud API REST integration that uploads the adapter's output to
  Hub-managed drones for vendor-emulator-grade testing.

Either path is operator-side + non-trivial; this scaffold defines the
contract.
"""

from __future__ import annotations

from typing import Any

from flight_ops._version import MODEL_VERSION_REGISTRY, AdapterVersion
from flight_ops.mission import Mission
from flight_ops.telemetry import TelemetryRecord


class DjiMsdkExporter:
    """Vendor adapter for DJI MSDK V5 mission upload + telemetry parsing.

    Operator declares ``vendor_sdk_version`` at construction time; recorded
    for audit. Currently scaffolded — see module docstring + ADR-0026.

    Parameters
    ----------
    vendor_sdk_version:
        DJI MSDK version string (e.g. ``"V5"``, ``"V5.4.0"``). Recorded
        for audit trail; not validated at scaffold stage.
    """

    REGISTRY_KEY: str = "dji_msdk"

    def __init__(self, *, vendor_sdk_version: str) -> None:
        if not vendor_sdk_version or not vendor_sdk_version.strip():
            raise ValueError(
                "DjiMsdkExporter.vendor_sdk_version must be a non-empty string"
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
        """Convert a Mission into DJI MSDK V5 WaypointMissionV2-format JSON.

        Scaffold stage: not implemented. Per ADR-0026 §"Forward work", the
        implementation lands when a companion mobile app or DJI Cloud API
        integration is in place to consume the output.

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
                f"DjiMsdkExporter.serialize.mission must be a Mission instance; "
                f"got {type(mission).__name__}"
            )
        raise NotImplementedError(
            "DjiMsdkExporter.serialize() is not implemented at the scaffold "
            "stage. Per ADR-0026, candidate-stage advancement requires either "
            "(a) a companion Android/iOS mobile app integration exercising "
            "real MSDK calls + vendor-emulator validation, OR (b) DJI Cloud "
            "API REST integration uploading missions to Hub-managed drones. "
            f"Current adapter version: {self.adapter_version_str}. See "
            "docs/adr/ADR-0026-flight-ops-module-scaffold-dji-msdk.md "
            "§'Forward work' for the migration plan."
        )

    def parse_telemetry(self, blob: dict[str, Any]) -> TelemetryRecord:
        """Convert a DJI MSDK telemetry payload into a TelemetryRecord.

        Scaffold stage: not implemented. Per ADR-0026, parsing the MSDK
        telemetry stream requires either real MSDK telemetry samples (from
        a companion app) or DJI Cloud API telemetry-stream samples — both
        operator-side prerequisites.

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
                f"DjiMsdkExporter.parse_telemetry.blob must be a dict; "
                f"got {type(blob).__name__}"
            )
        raise NotImplementedError(
            "DjiMsdkExporter.parse_telemetry() is not implemented at the "
            "scaffold stage. Per ADR-0026, real MSDK telemetry samples "
            "(via companion app OR Cloud API) are required to validate the "
            f"parsing. Current adapter version: {self.adapter_version_str}."
        )


__all__ = ["DjiMsdkExporter"]
