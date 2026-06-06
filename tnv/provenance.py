"""Radiometric provenance appendix data assembly (unscoped customer-
value item from the 2026-06-05 three-perspective evaluation).

**The use case**: every inspection report ships a one-section appendix
recording — for the regulator + the customer's reliability engineer —
which SDK shimmed each frame's °C inversion, which IEC formula version
computed atmospheric transmittance, and where every calibration value
(emissivity / distance / NUC age / atmospheric env) came from
(operator-supplied vs. EXIF-derived vs. SDK-default). Closes the
regulator-replayability loop the camera-calibration + SDK-shim arcs
built toward: the provenance was already in the audit log + just
needed surfacing.

**Source of truth**: the site's ``analysis/audit_log.jsonl``. This
module is a *reader* over the audit log — never re-derives values, never
emits. The three events consumed:

* ``calibration.source_resolved`` (always emitted by ``tnv.detect`` for
  R-JPEG + ortho runs) — carries emissivity / sensor_calibration_id /
  calibration_date / nuc_last_done source attribution + the resolved
  values.
* ``calibration.atmospheric_transmittance_resolved`` (R-JPEG runs only;
  the ortho path's transmittance is baked in by Terra / Pix4D) —
  carries the IEC Annex B formula version + the resolved τ + the
  distance source label (per-frame EXIF vs. mission intake vs. SDK
  default).
* ``extraction.radiometric_inverted`` (substation today; solar pending
  the mission-level emit in the SDK-shim arc's PR ε') — carries the
  per-vendor frame counts that identify which SDK shimmed the run.

**Graceful degrade**: each event is optional. A pre-SDK-shim site has
``calibration.source_resolved`` only; a substation site adds
``extraction.radiometric_inverted``; an ortho-only site skips
``calibration.atmospheric_transmittance_resolved``. The
:class:`ProvenanceReport` dataclass surfaces missing data as ``None`` /
``""`` so the template renders a "not recorded" row rather than an
empty section.

**Audit-log only; no IO outside that**: the module reads exactly the
audit log via :func:`tnv.audit_log.read_events`; the file may be absent
(e.g. a fresh demo site), in which case :func:`build_provenance_report`
returns the appendix's "no audit log on file" sentinel rather than
raising.

Pure functions on top of the audit log. Never raises. The PDF + portal
renderers (PR #100/#101 lineage) consume the dataclass via
:func:`tnv.provenance.provenance_template_payload`.
"""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

logger = logging.getLogger(__name__)


#: When the audit log records a vendor key, this table maps it to the
#: human-readable SDK identity surfaced in the appendix. The mapping
#: tracks PyPI package names for ``flirpy`` / ``dji_thermal_sdk`` so
#: the regulator + customer can identify the exact binding lineage
#: without having to read the radiometric_inverted event payload.
_SDK_LABELS: dict[str, str] = {
    "flir": "flirpy (open-source FLIR Planck inversion)",
    "dji": "DJI Thermal SDK (dji_thermal_sdk PyPI wrapper)",
    "workswell": "Workswell SDK (proprietary; not bundled)",
    "iec_annex_b": "IEC TS 62446-3 Annex B atmospheric model",
    "unknown": "Unknown — vendor not identified from EXIF",
}


#: Calibration-source labels in the appendix. The audit log uses
#: terse machine slugs (`"acquisition"` / `"exif"` / `"iec_default"` /
#: ...); the appendix renders the regulator-facing human form so a
#: compliance review doesn't need a glossary lookup.
_SOURCE_LABELS: dict[str, str] = {
    "acquisition": "Operator-supplied (intake)",
    "detect_legacy": "Operator-supplied (legacy detect config)",
    "exif": "EXIF-derived (per-frame DJI tag)",
    "iec_default": "IEC TS 62446-3 default",
    "intake": "Mission intake (default altitude)",
    "sdk_default": "SDK embedded default",
    "missing": "Not recorded",
}


@dataclass(frozen=True)
class CalibrationField:
    """One row in the appendix's calibration-source table."""
    field_name: str       # Operator-facing label (e.g. "Emissivity")
    value: str            # Resolved value as a display string
    source: str           # Slug from the audit log
    source_label: str     # Human-readable form of source


@dataclass(frozen=True)
class ProvenanceReport:
    """Mission-level radiometric provenance for one inspection.

    Carries the three pieces of information the regulator-replayable
    appendix surfaces:

    * Which SDK shimmed the °C inversion (with vendor frame counts when
      a ``radiometric_inverted`` event is in the audit log).
    * Which IEC formula version computed atmospheric transmittance
      (when the R-JPEG path emitted a transmittance event).
    * Per-calibration-parameter source attribution.

    A blank report (no events found) surfaces ``available=False`` so
    the renderer can show a "audit log not on file" sentinel instead
    of a partially-populated section.
    """
    available: bool
    sdk_shim_label: str = ""
    vendor_counts: dict[str, int] = field(default_factory=dict)
    formula_version: str = ""
    formula_label: str = ""
    transmittance: float | None = None
    distance_m: float | None = None
    distance_source_label: str = ""
    frame_count: int = 0
    calibration_fields: tuple[CalibrationField, ...] = ()


def build_provenance_report(site_dir: Path) -> ProvenanceReport:
    """Assemble the appendix data from the site's audit log.

    Best-effort. Returns a blank report (``available=False``) when the
    audit log is absent or carries none of the three provenance events
    — the template renders a "not available" sentinel in that case so
    pre-shim sites still produce a valid PDF.
    """
    from tnv.audit_log import read_events

    try:
        events = read_events(site_dir)
    except Exception:  # pragma: no cover — read_events is defensive
        logger.exception("provenance: read_events failed at %s", site_dir)
        return ProvenanceReport(available=False)

    source_resolved = _last_event(events, "calibration.source_resolved")
    atmospheric = _last_event(
        events, "calibration.atmospheric_transmittance_resolved",
    )
    radiometric = _last_event(events, "extraction.radiometric_inverted")

    if source_resolved is None and atmospheric is None and radiometric is None:
        return ProvenanceReport(available=False)

    sdk_label, vendor_counts, frame_count = _resolve_sdk_identity(
        radiometric, atmospheric,
    )
    formula_version, formula_label = _resolve_formula(atmospheric)
    transmittance, distance_m, distance_source_label = (
        _resolve_atmospheric_inputs(atmospheric)
    )
    calibration_fields = _build_calibration_fields(source_resolved, atmospheric)

    return ProvenanceReport(
        available=True,
        sdk_shim_label=sdk_label,
        vendor_counts=vendor_counts,
        formula_version=formula_version,
        formula_label=formula_label,
        transmittance=transmittance,
        distance_m=distance_m,
        distance_source_label=distance_source_label,
        frame_count=frame_count,
        calibration_fields=calibration_fields,
    )


def provenance_template_payload(report: ProvenanceReport) -> dict:
    """Project the dataclass into a Jinja2-friendly dict.

    The template consumes ``provenance.available`` to gate the whole
    section; the rest of the keys are safe to reference even when
    ``available`` is false (they default to empty / None).
    """
    return {
        "available": report.available,
        "sdk_shim_label": report.sdk_shim_label,
        "vendor_counts": dict(report.vendor_counts),
        "formula_version": report.formula_version,
        "formula_label": report.formula_label,
        "transmittance": report.transmittance,
        "transmittance_pct": (
            f"{report.transmittance * 100:.1f}%"
            if report.transmittance is not None else ""
        ),
        "distance_m": report.distance_m,
        "distance_source_label": report.distance_source_label,
        "frame_count": report.frame_count,
        "calibration_fields": [
            {
                "field_name": f.field_name,
                "value": f.value,
                "source": f.source,
                "source_label": f.source_label,
            }
            for f in report.calibration_fields
        ],
    }


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _last_event(events: Iterable[dict], event_type: str) -> dict | None:
    """Return the most recent event of *event_type* or ``None``.

    Audit log lines are append-only + chronological; the appendix wants
    the last value (the most recent extraction / detect run's
    provenance) so re-running detect against the same site reflects the
    latest provenance rather than the first.
    """
    chosen: dict | None = None
    for event in events:
        if event.get("event_type") == event_type:
            chosen = event
    return chosen


def _resolve_sdk_identity(
    radiometric: dict | None, atmospheric: dict | None,
) -> tuple[str, dict[str, int], int]:
    """Pull the SDK identity from the radiometric_inverted event when
    present; fall back to the atmospheric event's formula_version when
    the SDK-side emit hasn't run (solar today; per the SDK-shim memo's
    Q1 deferral on solar's mission-level aggregation).
    """
    if radiometric is not None:
        details = radiometric.get("details", {}) or {}
        vendor_counts = _coerce_int_counter(details.get("vendor_counts"))
        frame_count = _coerce_int(details.get("frame_count"))
        if vendor_counts:
            top = max(vendor_counts, key=lambda k: vendor_counts[k])
            label = _SDK_LABELS.get(top, top)
            return label, vendor_counts, frame_count

    if atmospheric is not None:
        formula = (atmospheric.get("details", {}) or {}).get("formula_version")
        if formula:
            return _SDK_LABELS["iec_annex_b"], {}, 0

    return _SDK_LABELS["unknown"], {}, 0


def _resolve_formula(atmospheric: dict | None) -> tuple[str, str]:
    """Return (formula_version, human_label) from the transmittance event."""
    if atmospheric is None:
        return "", ""
    details = atmospheric.get("details", {}) or {}
    version = str(details.get("formula_version") or "")
    if not version:
        return "", "Not recorded (atmospheric correction skipped)"
    if "iec-ts-62446-3" in version:
        return version, "IEC TS 62446-3 Annex B (FLIR ATM form)"
    if "flir-atm-via-flirpy" in version:
        return version, "FLIR ATM via flirpy (per-file embedded coefficients)"
    return version, version


def _resolve_atmospheric_inputs(
    atmospheric: dict | None,
) -> tuple[float | None, float | None, str]:
    """Return (transmittance, distance_m, distance_source_label) for the
    appendix's atmospheric-correction row."""
    if atmospheric is None:
        return None, None, ""
    details = atmospheric.get("details", {}) or {}
    transmittance = _coerce_float(details.get("transmittance"))
    distance_m = _coerce_float(details.get("distance_m"))
    distance_source = str(details.get("distance_source") or "")
    distance_source_label = _SOURCE_LABELS.get(
        distance_source, distance_source or _SOURCE_LABELS["missing"],
    )
    return transmittance, distance_m, distance_source_label


def _build_calibration_fields(
    source_resolved: dict | None, atmospheric: dict | None,
) -> tuple[CalibrationField, ...]:
    """Project the calibration.source_resolved + transmittance events
    into the appendix's calibration table rows."""
    if source_resolved is None:
        return ()
    details = source_resolved.get("details", {}) or {}
    rows: list[CalibrationField] = []

    emissivity_source = str(details.get("emissivity_source") or "missing")
    emissivity_value = _coerce_float(details.get("emissivity_value"))
    rows.append(CalibrationField(
        field_name="Emissivity",
        value=f"{emissivity_value:.2f}" if emissivity_value is not None else "—",
        source=emissivity_source,
        source_label=_SOURCE_LABELS.get(emissivity_source, emissivity_source),
    ))

    sensor_id_source = str(details.get("sensor_calibration_id_source") or "missing")
    rows.append(CalibrationField(
        field_name="Sensor calibration ID",
        value=("On file" if sensor_id_source != "missing" else "Not recorded"),
        source=sensor_id_source,
        source_label=_SOURCE_LABELS.get(sensor_id_source, sensor_id_source),
    ))

    cal_date_source = str(details.get("calibration_date_source") or "missing")
    rows.append(CalibrationField(
        field_name="Sensor calibration date",
        value=("On file" if cal_date_source != "missing" else "Not recorded"),
        source=cal_date_source,
        source_label=_SOURCE_LABELS.get(cal_date_source, cal_date_source),
    ))

    nuc_source = str(details.get("nuc_last_done_source") or "missing")
    nuc_value = details.get("nuc_last_done_value")
    rows.append(CalibrationField(
        field_name="Last NUC",
        value=(str(nuc_value) if nuc_value else "Not recorded"),
        source=nuc_source,
        source_label=_SOURCE_LABELS.get(nuc_source, nuc_source),
    ))

    if atmospheric is not None:
        atm = atmospheric.get("details", {}) or {}
        distance_source = str(atm.get("distance_source") or "missing")
        distance_m = _coerce_float(atm.get("distance_m"))
        rows.append(CalibrationField(
            field_name="Distance (atmospheric correction)",
            value=(f"{distance_m:.1f} m" if distance_m is not None else "—"),
            source=distance_source,
            source_label=_SOURCE_LABELS.get(distance_source, distance_source),
        ))

    return tuple(rows)


def _coerce_int(value) -> int:
    if value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _coerce_float(value) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _coerce_int_counter(value) -> dict[str, int]:
    """Project a {str: int-ish} mapping to {str: int}; empty dict on
    anything weirder."""
    if not isinstance(value, dict):
        return {}
    counter: Counter[str] = Counter()
    for k, v in value.items():
        if not isinstance(k, str):
            continue
        try:
            counter[k] = int(v)
        except (TypeError, ValueError):
            continue
    return dict(counter)


__all__ = [
    "CalibrationField",
    "ProvenanceReport",
    "build_provenance_report",
    "provenance_template_payload",
]
