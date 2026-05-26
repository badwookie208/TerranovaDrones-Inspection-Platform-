"""
Flight-ops publishability gate — validates a Mission + vendor adapter
combination BEFORE upload.

Per ADR-0026 §"Forward work" + ADR-0025 (platform-focus strategic pivot;
Priority 1 work), this module integrates the ``flight_ops/`` layer with
the platform's existing ``tnv/`` deliverable-discipline pattern. Unlike
``tnv/methane.py`` / ``tnv/substation.py`` / ``tnv/detect.py`` which run
AFTER data ingestion to produce customer deliverables, this gate runs
BEFORE mission upload to refuse:

1. Missions emitted from ``-scaffold`` vendor adapters (NotImplementedError
   would fire anyway; this gate surfaces the operator-readable reason
   first).
2. Missions that violate the supplied geofence (or the mission's own
   ``geofence_geojson``).
3. Missions that violate the LAANC airspace ceiling at any waypoint.

Stages + publishability semantics
---------------------------------
- ``scaffold`` — BLOCKED. Adapter's ``serialize()`` raises
  ``NotImplementedError``; mission cannot be uploaded.
- ``candidate`` — PERMITTED with stage warning. Adapter serializes against
  vendor emulator; no real flight execution. Suitable for integration
  testing.
- ``shadow`` — PERMITTED. Real flight execution observed-only; outputs
  not yet customer-deliverable.
- ``prod`` — PERMITTED + CUSTOMER-DELIVERABLE. Multi-drone-unit field-
  tested. Only stage where ``is_customer_deliverable`` is True.

The two booleans on ``FlightOpsPublishabilityResult`` answer different
operator questions:
- ``is_publishable`` — "Will the upload succeed?" (i.e., the adapter is
  not scaffold + geofence + LAANC checks pass).
- ``is_customer_deliverable`` — "Can the resulting flight produce
  customer-facing artifacts?" (i.e., ``is_publishable`` AND adapter is
  at ``-prod`` stage).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Protocol, Union

from flight_ops._version import AdapterVersion
from flight_ops.geofence import (
    GeofenceViolation,
    LaancAirspaceLookup,
    validate_mission_against_geofence,
    validate_mission_against_laanc,
)
from flight_ops.mission import Mission


# --------------------------------------------------------------------------- #
# Stage policy
# --------------------------------------------------------------------------- #

PUBLISHABLE_ADAPTER_STAGES: frozenset[str] = frozenset({"candidate", "shadow", "prod"})
CUSTOMER_DELIVERABLE_STAGES: frozenset[str] = frozenset({"prod"})
SCAFFOLD_STAGE: str = "scaffold"


# --------------------------------------------------------------------------- #
# Exporter protocol — accepts any vendor adapter (DJI / Skydio / MAVLink / ...)
# --------------------------------------------------------------------------- #


class Exporter(Protocol):
    """Structural protocol satisfied by all vendor adapters in flight_ops.adapters.

    Any class with the ``adapter_version`` + ``adapter_version_str`` properties
    and a ``serialize(mission) -> str`` method satisfies this protocol.
    Used to type ``validate_mission_for_upload`` without hard-importing
    each vendor adapter class.
    """

    @property
    def adapter_version(self) -> AdapterVersion: ...

    @property
    def adapter_version_str(self) -> str: ...

    def serialize(self, mission: Mission) -> str: ...


# --------------------------------------------------------------------------- #
# Result + error types
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class FlightOpsPublishabilityResult:
    """Outcome of the publishability gate for a (mission, exporter) pair."""

    is_publishable: bool
    is_customer_deliverable: bool
    adapter_version: str  # canonical "<name>-<semver>-<stage>"
    adapter_stage: str
    geofence_violations: tuple[GeofenceViolation, ...]
    laanc_violations: tuple[GeofenceViolation, ...]
    blocking_reasons: tuple[str, ...]
    warnings: tuple[str, ...]

    def summary(self) -> str:
        """Operator-readable single-string summary for logs + error messages."""
        parts: list[str] = []
        verdict = "PUBLISHABLE" if self.is_publishable else "BLOCKED"
        if self.is_publishable and self.is_customer_deliverable:
            verdict = "PUBLISHABLE + CUSTOMER-DELIVERABLE"
        parts.append(
            f"[flight-ops gate] {verdict}; adapter={self.adapter_version}"
        )
        if self.blocking_reasons:
            parts.append("Blocking reasons:")
            for reason in self.blocking_reasons:
                parts.append(f"  - {reason}")
        if self.warnings:
            parts.append("Warnings:")
            for w in self.warnings:
                parts.append(f"  - {w}")
        if self.geofence_violations:
            parts.append(
                f"Geofence violations ({len(self.geofence_violations)}):"
            )
            for v in self.geofence_violations:
                parts.append(f"  - waypoint[{v.waypoint_index}]: {v.detail}")
        if self.laanc_violations:
            parts.append(f"LAANC violations ({len(self.laanc_violations)}):")
            for v in self.laanc_violations:
                parts.append(f"  - waypoint[{v.waypoint_index}]: {v.detail}")
        return "\n".join(parts)


class PublishabilityError(RuntimeError):
    """Raised by ``serialize_or_raise`` when the gate blocks an upload."""

    def __init__(self, result: FlightOpsPublishabilityResult) -> None:
        super().__init__(result.summary())
        self.result = result


# --------------------------------------------------------------------------- #
# Public entry points
# --------------------------------------------------------------------------- #


def validate_mission_for_upload(
    mission: Mission,
    exporter: Exporter,
    *,
    laanc_lookup: Optional[LaancAirspaceLookup] = None,
    geofence_buffer_m: float = 0.0,
    geofence_geojson_override: Optional[Union[str, dict[str, Any]]] = None,
) -> FlightOpsPublishabilityResult:
    """Run the publishability gate on a (mission, exporter) pair.

    Parameters
    ----------
    mission
        The vendor-agnostic mission to validate.
    exporter
        A vendor adapter implementing the :class:`Exporter` protocol
        (e.g. ``DjiMsdkExporter``, ``SkydioExporter``, ``MavlinkExporter``).
    laanc_lookup
        Optional LAANC ceiling lookup. When None, the LAANC check is
        skipped and ``laanc_violations`` is empty. Operators serving
        non-US airspace typically pass ``StubLaancLookup()`` to enforce
        the Part 107 default ceiling.
    geofence_buffer_m
        Optional buffer in meters; passed to
        ``validate_mission_against_geofence``.
    geofence_geojson_override
        Optional geofence override. If provided, takes precedence over
        ``mission.geofence_geojson``. When neither is set, the geofence
        check is skipped (no violations recorded).

    Returns
    -------
    FlightOpsPublishabilityResult
        Structured result. ``is_publishable`` indicates whether upload
        is permitted; ``is_customer_deliverable`` indicates whether the
        resulting flight produces customer-facing artifacts.
    """
    adapter_v: AdapterVersion = exporter.adapter_version
    adapter_stage = adapter_v.stage
    adapter_version_str = exporter.adapter_version_str

    blocking_reasons: list[str] = []
    warnings: list[str] = []

    # Gate 1: adapter stage.
    if adapter_stage == SCAFFOLD_STAGE:
        blocking_reasons.append(
            f"Vendor adapter is at -scaffold stage ({adapter_version_str}); "
            "serialize() raises NotImplementedError. Per ADR-0026, "
            "candidate-stage advancement requires operator-side vendor SDK "
            "integration."
        )
    elif adapter_stage == "candidate":
        warnings.append(
            f"Vendor adapter is at -candidate stage ({adapter_version_str}); "
            "outputs are not yet customer-deliverable. Mission may flow to "
            "vendor emulator / integration test environment."
        )
    elif adapter_stage == "shadow":
        warnings.append(
            f"Vendor adapter is at -shadow stage ({adapter_version_str}); "
            "real flights observed-only. Customer-deliverable requires -prod."
        )
    elif adapter_stage not in PUBLISHABLE_ADAPTER_STAGES:
        # Unknown stage — defensive guard.
        blocking_reasons.append(
            f"Vendor adapter stage {adapter_stage!r} is not recognized "
            f"(expected one of {sorted(PUBLISHABLE_ADAPTER_STAGES) + [SCAFFOLD_STAGE]})."
        )

    # Gate 2: geofence.
    geofence_violations = tuple(
        validate_mission_against_geofence(
            mission,
            geofence_geojson_override,
            buffer_m=geofence_buffer_m,
        )
    )
    if geofence_violations:
        blocking_reasons.append(
            f"{len(geofence_violations)} waypoint(s) violate the geofence."
        )

    # Gate 3: LAANC.
    if laanc_lookup is not None:
        laanc_violations = tuple(validate_mission_against_laanc(mission, laanc_lookup))
        if laanc_violations:
            blocking_reasons.append(
                f"{len(laanc_violations)} waypoint(s) exceed the LAANC ceiling."
            )
    else:
        laanc_violations = ()
        warnings.append(
            "LAANC lookup not supplied; airspace-ceiling check skipped. "
            "Pass StubLaancLookup() to enforce the 400 ft Part 107 default."
        )

    is_publishable = len(blocking_reasons) == 0
    is_customer_deliverable = is_publishable and (
        adapter_stage in CUSTOMER_DELIVERABLE_STAGES
    )

    return FlightOpsPublishabilityResult(
        is_publishable=is_publishable,
        is_customer_deliverable=is_customer_deliverable,
        adapter_version=adapter_version_str,
        adapter_stage=adapter_stage,
        geofence_violations=geofence_violations,
        laanc_violations=laanc_violations,
        blocking_reasons=tuple(blocking_reasons),
        warnings=tuple(warnings),
    )


def serialize_or_raise(
    mission: Mission,
    exporter: Exporter,
    *,
    laanc_lookup: Optional[LaancAirspaceLookup] = None,
    geofence_buffer_m: float = 0.0,
    geofence_geojson_override: Optional[Union[str, dict[str, Any]]] = None,
) -> str:
    """Validate then serialize the mission.

    Convenience wrapper around ``validate_mission_for_upload`` +
    ``exporter.serialize``. Raises ``PublishabilityError`` if the gate
    blocks the upload; otherwise returns the vendor-format payload.

    Operators choosing this path delegate the gate to the platform; the
    alternative is to call ``validate_mission_for_upload`` explicitly +
    inspect the result before invoking ``exporter.serialize``.
    """
    result = validate_mission_for_upload(
        mission,
        exporter,
        laanc_lookup=laanc_lookup,
        geofence_buffer_m=geofence_buffer_m,
        geofence_geojson_override=geofence_geojson_override,
    )
    if not result.is_publishable:
        raise PublishabilityError(result)
    return exporter.serialize(mission)


__all__ = [
    "Exporter",
    "FlightOpsPublishabilityResult",
    "PublishabilityError",
    "PUBLISHABLE_ADAPTER_STAGES",
    "CUSTOMER_DELIVERABLE_STAGES",
    "SCAFFOLD_STAGE",
    "validate_mission_for_upload",
    "serialize_or_raise",
]
