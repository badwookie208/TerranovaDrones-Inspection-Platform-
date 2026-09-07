"""Pre-flight gate + DJI Pilot 2 mission-template ingest (fifth
unscoped customer-value item from the 2026-06-05 three-perspective
evaluation).

**The use case** — two halves of one problem:

1. **The gate**. ``tnv.analyze`` refuses to run on a site whose
   operator hasn't recorded a pre-flight checklist confirmation
   (``[pre_flight_gate]`` block in ``site.toml``). The paper
   ``customers/_template/PRE-FLIGHT-INTAKE.md`` form has been the
   field-side discipline for months; this module makes the
   transcription back into ``site.toml`` enforceable rather than
   trust-based. Closes a real audit gap — today a forgotten paper
   form leaves no platform-side trace, just a missing PDF in
   ``sites/<id>/logs/``.

2. **The DJI Pilot 2 ingest**. The KMZ mission template loaded into
   the controller pre-flight (`waylines.wpml` inside the zip)
   carries the exact flight parameters the paper form asks the
   operator to transcribe by hand — altitude, gimbal pitch, photo
   interval, course angle, camera mode. Parsing it gives the
   appendix an automatic ground-truth record without depending on
   operator transcription accuracy.

**The gate posture** — hard. ``run_preflight_gate`` raises
:class:`PreflightGateError` when the checklist isn't confirmed and
``bypass`` isn't set. The bypass exists for sites that pre-date the
gate (the demo bundle + existing test fixtures) — explicit
``[pre_flight_gate].bypass = true`` + ``bypass_reason`` so the audit
log records *why* the gate was skipped. Operators on fresh sites
must confirm; legacy fixtures stay shippable.

**Audit event** — ``pipeline.preflight_gate_fired`` is appended to
``KNOWN_EVENT_TYPES`` + the ``test_invariants`` narrative. Always
emits, even on the pass path, so compliance can query the gate
outcome for any analyze run.

Pure-Python; stdlib-only (``zipfile`` + ``xml.etree.ElementTree``).
Never raises *during the parse* — a corrupt KMZ surfaces as
``DjiMissionTemplate(parse_error=...)`` rather than crashing the
analyze pipeline.
"""
from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


#: WPML (Waypoint Markup Language) is DJI's KML extension for Pilot 2
#: mission templates. The KMZ archive holds ``wpmz/waylines.wpml`` per
#: the WPML spec (DJI publishes the full schema at
#: https://developer.dji.com/doc/cloud-api-tutorial/en/api-reference/dji-wpml/).
#: The ``waylines.wpml`` file is the executed mission (resolved waypoints
#: + per-waypoint action lists); ``template.kml`` carries the original
#: planning surface. The gate prefers the resolved version so the
#: appendix reflects what was actually flown.
_KMZ_WAYLINES_PATH = "wpmz/waylines.wpml"

#: WPML namespace — every interesting element is prefixed with
#: ``wpml:`` in the KML body. The KML root uses the default KML
#: namespace, which we resolve via ElementTree's ``{ns}tag`` form.
_NS = {
    "kml": "http://www.opengis.net/kml/2.2",
    "wpml": "http://www.dji.com/wpmz/1.0.2",
}


@dataclass(frozen=True)
class DjiMissionTemplate:
    """Subset of the DJI Pilot 2 KMZ mission template the gate
    cares about. Every field defaults to ``None`` / ``0.0`` so a
    KMZ missing some elements still produces a partial record.

    The fields here mirror the paper checklist's transcription
    targets — the gate compares ``site.toml [flight]`` values
    against these and surfaces mismatches as warnings.

    A failed parse populates :attr:`parse_error` and leaves every
    other field at its default. Callers check ``parse_error`` (or
    :attr:`available`) before trusting any individual value.
    """
    available: bool = False
    altitude_m_agl: float | None = None
    gimbal_pitch_deg: float | None = None
    photo_interval_s: float | None = None
    auto_flight_speed_m_s: float | None = None
    course_angle_deg: float | None = None
    side_overlap_pct: float | None = None
    front_overlap_pct: float | None = None
    payload_image_format: str = ""
    waypoint_count: int = 0
    parse_error: str = ""


@dataclass(frozen=True)
class PreflightChecklist:
    """Operator-confirmed checklist state from ``site.toml``.

    ``checklist_completed`` is the load-bearing gate field; the
    rest are evidentiary so compliance can audit who confirmed
    what + when.
    """
    checklist_completed: bool = False
    confirmed_by: str = ""
    confirmed_at_utc: str = ""
    bypass: bool = False
    bypass_reason: str = ""
    dji_pilot2_mission_path: str = ""

    @property
    def gate_satisfied(self) -> bool:
        """The gate passes when either the checklist was confirmed
        OR the operator explicitly recorded a bypass + reason. Bypass
        without a reason still blocks — compliance needs the *why*
        on the audit record."""
        if self.bypass and self.bypass_reason.strip():
            return True
        return self.checklist_completed


@dataclass(frozen=True)
class PreflightGateResult:
    """Outcome of one gate evaluation.

    ``blocked`` is the operator-facing bool ``tnv.analyze`` keys on.
    ``reasons`` is the diagnostic list the audit event records so the
    operator + compliance can see *why* the gate fired.
    """
    blocked: bool
    reasons: tuple[str, ...]
    checklist: PreflightChecklist
    mission: DjiMissionTemplate
    mismatches: tuple[str, ...] = ()


class PreflightGateError(RuntimeError):
    """Raised by :func:`run_preflight_gate` when the gate blocks
    analyze. Carries the :class:`PreflightGateResult` so the caller's
    audit emit / CLI surface can read the reasons without re-running
    the evaluation."""

    def __init__(self, result: PreflightGateResult) -> None:
        self.result = result
        message = "; ".join(result.reasons) if result.reasons else "pre-flight gate blocked"
        super().__init__(
            f"pre-flight gate blocked: {message}. "
            "Fix path: open the operator GUI and click **New Inspection "
            "→ Acquisition conditions** to transcribe the paper "
            "PRE-FLIGHT-INTAKE form, or run `tnv wizard preflight "
            "<site_dir>` for the CLI walkthrough. The paper form's "
            "field layout is at "
            "customers/_template/PRE-FLIGHT-INTAKE-COMPLETED.toml.example."
        )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def read_preflight_checklist(site_cfg: dict) -> PreflightChecklist:
    """Project the ``[pre_flight_gate]`` block from a parsed
    ``site.toml`` into a :class:`PreflightChecklist`.

    Pure function; never raises. Missing block → default
    ``PreflightChecklist()`` (everything false / empty); analyze gates
    on ``gate_satisfied`` which is false in that case.
    """
    block = site_cfg.get("pre_flight_gate") if isinstance(
        site_cfg.get("pre_flight_gate"), dict,
    ) else {}
    return PreflightChecklist(
        checklist_completed=bool(block.get("checklist_completed", False)),
        confirmed_by=_str_or_empty(block.get("confirmed_by")),
        confirmed_at_utc=_str_or_empty(block.get("confirmed_at_utc")),
        bypass=bool(block.get("bypass", False)),
        bypass_reason=_str_or_empty(block.get("bypass_reason")),
        dji_pilot2_mission_path=_str_or_empty(
            block.get("dji_pilot2_mission")
        ),
    )


def parse_dji_pilot2_mission(kmz_path: Path) -> DjiMissionTemplate:
    """Parse a DJI Pilot 2 KMZ mission template into a
    :class:`DjiMissionTemplate`.

    Best-effort throughout. A missing file, corrupt zip, missing
    ``wpmz/waylines.wpml`` member, or unparseable XML all surface as
    ``DjiMissionTemplate(parse_error=...)`` rather than raising — the
    analyze gate degrades gracefully when the operator referenced a
    KMZ but the file was lost.

    Per the WPML spec, the resolved waylines XML carries:

    * ``wpml:globalHeight`` — mission altitude (AGL; the height-mode
      element clarifies whether it's relative or AMSL).
    * ``wpml:gimbalPitchAngle`` — gimbal pitch (degrees; negative for
      nadir-pointing).
    * ``wpml:autoFlightSpeed`` — cruise speed m/s.
    * ``wpml:globalShootDistance`` / ``wpml:imageInterval`` — photo
      cadence (one of two equivalent forms depending on shooting type).
    * ``wpml:globalWaypointHeadingAngle`` — course angle (degrees).
    * ``wpml:overlap`` block — side + front overlap percentages.
    * ``wpml:payloadInfo``/``wpml:imageFormat`` — the camera mode
      (``ir``, ``vis``, or both — paper checklist's "Wide AND
      Infrared ticked" item).
    """
    kmz_path = Path(kmz_path)
    if not kmz_path.is_file():
        return DjiMissionTemplate(parse_error=f"file not found: {kmz_path}")
    try:
        with zipfile.ZipFile(kmz_path) as zf:
            try:
                xml_bytes = zf.read(_KMZ_WAYLINES_PATH)
            except KeyError:
                return DjiMissionTemplate(
                    parse_error=f"member missing: {_KMZ_WAYLINES_PATH}",
                )
    except zipfile.BadZipFile as exc:
        return DjiMissionTemplate(parse_error=f"bad zip: {exc}")
    except OSError as exc:
        return DjiMissionTemplate(parse_error=f"OS error: {exc}")

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        return DjiMissionTemplate(parse_error=f"XML parse error: {exc}")

    return _project_waylines(root)


def run_preflight_gate(
    site_dir: Path,
    site_cfg: dict,
    *,
    audit_emit=None,
) -> PreflightGateResult:
    """Evaluate the gate + emit the audit event.

    The gate passes when ``checklist_completed=true`` OR an explicit
    ``bypass=true`` + ``bypass_reason`` are both on file. Either
    case emits ``pipeline.preflight_gate_fired`` (with
    ``blocked=false`` + ``reasons=[]``) so the compliance log
    records the gate outcome on every analyze run, not just the
    blocked path.

    The KMZ ingest is best-effort context. When
    ``[pre_flight_gate].dji_pilot2_mission`` references a parseable
    KMZ, the gate compares the mission template's altitude /
    gimbal-pitch against ``[flight]`` values and surfaces material
    mismatches as ``mismatches`` on the result. Mismatches are
    *informational* — they don't block. The audit event carries
    them as a list so compliance can spot
    transcription-vs-mission-template drift.

    Raising is the caller's choice: :class:`PreflightGateError` is
    raised by :func:`enforce_preflight_gate`, not by this function.
    Some callers (the audit / dry-run paths) want the result
    without the exception.
    """
    checklist = read_preflight_checklist(site_cfg)
    mission = _resolve_mission(site_dir, checklist)

    reasons: list[str] = []
    if not checklist.gate_satisfied:
        if checklist.bypass and not checklist.bypass_reason.strip():
            reasons.append(
                "bypass=true requires a non-empty bypass_reason "
                "in [pre_flight_gate]"
            )
        else:
            reasons.append(
                "no pre-flight checklist confirmation on file. Open the "
                "operator GUI's **New Inspection → Acquisition "
                "conditions** panel to fill it in, or run "
                "`tnv wizard preflight <site_dir>` for the CLI "
                "walkthrough, or transcribe the paper PRE-FLIGHT-INTAKE "
                "form by hand into [pre_flight_gate].checklist_completed "
                "= true"
            )

    # 🔴 THE MISSION FILE SAYS WHETHER IT WILL CAPTURE THERMAL, AND NOTHING
    # LOOKED. `payload_image_format` had been parsed out of the KMZ into
    # `DjiMissionTemplate` since the mission-template work landed and was read
    # NOWHERE in the repo -- grep found zero consumers outside the parse.
    #
    # ⛔ That is the December 2025 Permian substation flight: 220 `_V.JPG`
    # frames, ZERO `_T.JPG`. The payload was never set to record thermal and
    # nobody noticed until the card was on a desk. The sortie was wasted, on a
    # site that then went under construction.
    #
    # BLOCKING, not informational. The paper form already marks this
    # "STOP IF NO" (`customers/_template/PRE-FLIGHT-INTAKE.md`), so a warning
    # that lets the flight proceed is the wrong shape -- and this is the one
    # failure where proceeding costs a whole sortie rather than a re-run.
    #
    # ⛔ Fires only when ALL THREE hold, because a gate that refuses flights it
    # should not is how a real gate gets switched off:
    #   1. a KMZ mission exists (a hand-flown sortie has nothing to check),
    #   2. the mission actually DECLARES a format -- an empty string means the
    #      KMZ did not say, which is not the same as "visible only", and
    #      inventing a refusal from silence is the failure this file guards
    #      against elsewhere,
    #   3. this inspection expects thermal at all (not agriculture's NDVI or
    #      methane's OGI).
    declared = (mission.payload_image_format or "").strip().lower()
    if (
        mission.available
        and declared
        and not _declares_thermal(declared)
        and _expects_thermal_capture(site_cfg)
    ):
        reasons.append(
            "the KMZ mission captures "
            f"'{mission.payload_image_format}' — no thermal/IR component. "
            "Flying it produces visible frames only, and a thermal "
            "inspection cannot be built from them. Set the payload to "
            "record IR in DJI Pilot, re-export the mission, and try again. "
            "If this really is a visible-only sortie, record "
            "[pre_flight_gate].bypass = true with a reason."
        )

    mismatches = _detect_mismatches(site_cfg, mission)

    result = PreflightGateResult(
        blocked=bool(reasons),
        reasons=tuple(reasons),
        checklist=checklist,
        mission=mission,
        mismatches=mismatches,
    )

    if audit_emit is not None:
        _emit_gate_event(site_dir, site_cfg, result, audit_emit)
    return result


def enforce_preflight_gate(
    site_dir: Path,
    site_cfg: dict,
    *,
    audit_emit=None,
) -> PreflightGateResult:
    """Run the gate and raise :class:`PreflightGateError` when it
    blocks. Callers that want the failure surfaced as an exception
    (``tnv.analyze``) use this; callers that just want the result
    (a hypothetical operator-facing "would this analyze run be
    blocked?" surface) use :func:`run_preflight_gate` directly.
    """
    result = run_preflight_gate(site_dir, site_cfg, audit_emit=audit_emit)
    if result.blocked:
        raise PreflightGateError(result)
    return result


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _resolve_mission(
    site_dir: Path, checklist: PreflightChecklist,
) -> DjiMissionTemplate:
    """Resolve the KMZ path from the checklist (relative to
    ``site_dir``) + parse it. No KMZ → empty
    :class:`DjiMissionTemplate`."""
    if not checklist.dji_pilot2_mission_path:
        return DjiMissionTemplate()
    raw = checklist.dji_pilot2_mission_path
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = site_dir / raw
    return parse_dji_pilot2_mission(candidate)


def _project_waylines(root: ET.Element) -> DjiMissionTemplate:
    """Walk the parsed WPML tree + project the fields the appendix
    cares about. Per-field absence falls through to ``None`` defaults."""
    altitude = _find_text_as_float(root, ".//wpml:globalHeight")
    gimbal_pitch = _find_text_as_float(
        root, ".//wpml:gimbalPitchAngle",
    )
    if gimbal_pitch is None:
        gimbal_pitch = _find_text_as_float(
            root, ".//wpml:gimbalPitchRotateAngle",
        )
    flight_speed = _find_text_as_float(root, ".//wpml:autoFlightSpeed")
    course_angle = _find_text_as_float(
        root, ".//wpml:globalWaypointHeadingAngle",
    )
    side_overlap = _find_text_as_float(
        root, ".//wpml:overlap/wpml:orthoLidarOverlapW",
    )
    if side_overlap is None:
        side_overlap = _find_text_as_float(root, ".//wpml:sideOverlap")
    front_overlap = _find_text_as_float(
        root, ".//wpml:overlap/wpml:orthoLidarOverlapH",
    )
    if front_overlap is None:
        front_overlap = _find_text_as_float(root, ".//wpml:frontOverlap")
    photo_interval = _find_text_as_float(
        root, ".//wpml:imageInterval",
    )
    if photo_interval is None:
        photo_interval = _find_text_as_float(root, ".//wpml:shootingInterval")
    image_format = _find_text(root, ".//wpml:imageFormat")
    waypoint_count = len(root.findall(".//wpml:Placemark", _NS))

    return DjiMissionTemplate(
        available=True,
        altitude_m_agl=altitude,
        gimbal_pitch_deg=gimbal_pitch,
        photo_interval_s=photo_interval,
        auto_flight_speed_m_s=flight_speed,
        course_angle_deg=course_angle,
        side_overlap_pct=side_overlap,
        front_overlap_pct=front_overlap,
        payload_image_format=image_format,
        waypoint_count=waypoint_count,
    )


def _find_text(root: ET.Element, xpath: str) -> str:
    el = root.find(xpath, _NS)
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def _find_text_as_float(root: ET.Element, xpath: str) -> float | None:
    text = _find_text(root, xpath)
    if not text:
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _expects_thermal_capture(site_cfg: dict) -> bool:
    """Whether this inspection's whole point is a thermal image.

    ⛔ Scoped deliberately. Agriculture flies NDVI/multispectral and methane
    flies OGI; refusing those for "no IR" would block legitimate work and
    teach the operator to bypass the gate. A gate that fires on flights it
    should not is how a real gate gets switched off.

    Solar on this platform is thermal PV inspection by definition. Substation
    is thermal only when its modality says so.
    """
    identity = site_cfg.get("identity")
    vertical = ""
    if isinstance(identity, dict):
        vertical = str(identity.get("vertical") or "").strip().lower()
    if not vertical:
        # Structural inference, same rule the sensitivity resolver uses: a
        # `[substation]` block means a substation site even when nothing
        # declared it.
        if isinstance(site_cfg.get("substation"), dict):
            vertical = "substation"
        elif isinstance(site_cfg.get("array"), dict) or "detect" in site_cfg:
            vertical = "solar"

    if vertical == "solar":
        return True
    if vertical == "substation":
        sub = site_cfg.get("substation")
        modality = ""
        if isinstance(sub, dict):
            modality = str(sub.get("modality") or "").strip().lower()
        # An unset modality on a substation site defaults to the thermal path
        # the pipeline actually runs, so the gate applies.
        return modality in ("", "thermal_radiometric")
    return False


def _detect_mismatches(
    site_cfg: dict, mission: DjiMissionTemplate,
) -> tuple[str, ...]:
    """Surface material drift between the KMZ mission template + the
    operator-transcribed ``[flight]`` values. Informational only — the
    gate doesn't block on mismatches, but the audit event carries them
    so compliance can flag transcription accuracy.

    Material thresholds chosen so trivial rounding (e.g. 40.0 vs 40)
    doesn't produce noise:

    * Altitude: ± 1 m
    * Gimbal pitch: ± 1°
    """
    if not mission.available:
        return ()
    flight = site_cfg.get("flight") if isinstance(
        site_cfg.get("flight"), dict,
    ) else {}
    mismatches: list[str] = []
    altitude = _coerce_float(flight.get("altitude_m_agl"))
    if (
        mission.altitude_m_agl is not None
        and altitude is not None
        and abs(mission.altitude_m_agl - altitude) > 1.0
    ):
        mismatches.append(
            f"altitude mismatch: site.toml [flight].altitude_m_agl="
            f"{altitude} vs KMZ globalHeight={mission.altitude_m_agl}"
        )
    gimbal_pitch = _coerce_float(flight.get("gimbal_pitch_deg"))
    if (
        mission.gimbal_pitch_deg is not None
        and gimbal_pitch is not None
        and abs(mission.gimbal_pitch_deg - gimbal_pitch) > 1.0
    ):
        mismatches.append(
            f"gimbal pitch mismatch: site.toml [flight]."
            f"gimbal_pitch_deg={gimbal_pitch} vs KMZ "
            f"gimbalPitchAngle={mission.gimbal_pitch_deg}"
        )

    # ⚠️ The payload/thermal check used to live here as a mismatch. It is now a
    # BLOCKING reason in `run_preflight_gate` (owner decision, 2026-09-06) --
    # the paper form marks it "STOP IF NO", so informing about it and
    # proceeding was the wrong shape. Kept out of `mismatches` deliberately so
    # it is reported once, not twice.
    return tuple(mismatches)


#: Tokens DJI uses in `payload_image_format` for a thermal stream. `ir` is the
#: one the M3T writes ("wide,ir"); the others are accepted so a firmware or
#: airframe that spells it differently is not read as visible-only.
_THERMAL_FORMAT_TOKENS = ("ir", "infrared", "thermal")


def _declares_thermal(image_format: str) -> bool:
    """Whether a KMZ `payload_image_format` includes a thermal stream.

    Matches on comma-separated TOKENS rather than a substring, because
    substring matching would find "ir" inside "wide" spelled other ways and,
    worse, could read a visible-only format as thermal -- the direction that
    lets the December failure through again.
    """
    tokens = {t.strip() for t in image_format.replace(";", ",").split(",")}
    return any(t in tokens for t in _THERMAL_FORMAT_TOKENS)


def _emit_gate_event(
    site_dir: Path, site_cfg: dict, result: PreflightGateResult, audit_emit,
) -> None:
    """Best-effort audit emit. Never raises — an audit-log write
    failure must not turn into a swap-the-gate-outcome bug downstream."""
    try:
        detect_cfg = site_cfg.get("detect") if isinstance(
            site_cfg.get("detect"), dict,
        ) else {}
        site_block = site_cfg.get("site") if isinstance(
            site_cfg.get("site"), dict,
        ) else {}
        customer_block = site_cfg.get("customer") if isinstance(
            site_cfg.get("customer"), dict,
        ) else {}
        flight_block = site_cfg.get("flight") if isinstance(
            site_cfg.get("flight"), dict,
        ) else {}
        audit_emit(
            site_dir=site_dir,
            tenant_id=str(
                detect_cfg.get("tenant_id")
                or customer_block.get("slug")
                or ""
            ),
            site_id=str(
                detect_cfg.get("site_id")
                or site_block.get("short_id")
                or ""
            ),
            mission_id=str(
                detect_cfg.get("mission_id")
                or flight_block.get("date")
                or ""
            ),
            domain="solar",
            actor="tnv.preflight.gate",
            event_type="pipeline.preflight_gate_fired",
            severity="warning" if result.blocked else "info",
            details={
                "blocked": result.blocked,
                "reasons": list(result.reasons),
                "checklist_completed": result.checklist.checklist_completed,
                "bypass": result.checklist.bypass,
                "bypass_reason": result.checklist.bypass_reason,
                "confirmed_by": result.checklist.confirmed_by,
                "confirmed_at_utc": result.checklist.confirmed_at_utc,
                "dji_pilot2_mission_available": result.mission.available,
                "dji_pilot2_parse_error": result.mission.parse_error,
                "mismatches": list(result.mismatches),
            },
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception(
            "preflight: gate audit emit failed at %s", site_dir,
        )


def _str_or_empty(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _coerce_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


__all__ = [
    "DjiMissionTemplate",
    "PreflightChecklist",
    "PreflightGateError",
    "PreflightGateResult",
    "enforce_preflight_gate",
    "parse_dji_pilot2_mission",
    "read_preflight_checklist",
    "run_preflight_gate",
]
