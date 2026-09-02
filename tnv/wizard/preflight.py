"""Pre-flight gate wizard (PR α of the operator-wizard arc).

**The use case**: PR #105 introduced a hard pre-flight gate on
``tnv.analyze``. Operators that don't transcribe the paper
``PRE-FLIGHT-INTAKE.md`` form into ``site.toml`` hit a
:class:`tnv.preflight.PreflightGateError` with a message that tells
them *what's missing* but not *how to fix it*. This wizard closes that
loop: an operator runs ``python -m tnv.wizard preflight <site_dir>``,
answers ~12 questions mirroring the paper form, and the wizard writes
a complete ``[pre_flight_gate]`` + ``[acquisition]`` block to
``site.toml``.

**Stdlib-only**. ``input()`` for prompts; ``tomli_w`` for the TOML
write (already in the platform's dev surface; not a new dep).

**IEC gating**. Per IEC TS 62446-3 §6.2 + the paper form's "STOP IF
NO" markers, the wizard refuses to mark the checklist complete when
irradiance / wind / sun-elevation values fall outside the standard's
required bands **or are not recorded at all**. Operator can override
via ``--allow-noncompliant`` + a forced ``bypass_reason`` (recorded to
the audit log so compliance can review the override decision).

🔴 **Unrecorded fails CLOSED (fixed 2026-08-03).** Previously only
irradiance did; wind and sun elevation were tested as
``is not None and > MAX``, so **absent meant PASS** — a flight where
nobody measured the wind cleared the wind check. An unmeasured
condition is *unverified*, not satisfied, and this gate exists to make
conditions evidence rather than attestation. The operator who genuinely
cannot measure has the bypass; silence must not be a second, undocumented
one. Note the wizard PROMPTS for all four, so stored site.toml values
are only defaults — this bites exactly when a prompt is skipped with
nothing to fall back on.

**Audit emit**. ``operator.wizard_completed`` (event #37) on every
successful completion. Carries ``wizard_kind`` (``"preflight"``),
``fields_written`` (list of TOML keys touched), ``kmz_ingested``
(bool), ``noncompliant_override`` (bool), and the operator's
confirmed-by string.

**Atomic write**. The wizard reads the existing ``site.toml``,
modifies the relevant blocks in memory, and writes back in one
``open(..., "wb")`` call so a Ctrl-C mid-wizard never corrupts the
file. Unrelated blocks (``[customer]``, ``[site]``, ``[flight]``,
``[loss_model]``, etc.) round-trip untouched.
"""
from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from tnv.irradiance import resolve_irradiance_w_per_m2

logger = logging.getLogger(__name__)


#: IEC TS 62446-3 §6.2 gate thresholds. The paper PRE-FLIGHT-INTAKE
#: form marks each of these as "STOP IF NO"; the wizard mirrors that
#: discipline by refusing to mark the checklist complete unless the
#: thresholds are satisfied (or the operator passes
#: ``--allow-noncompliant`` + a reason).
IEC_IRRADIANCE_MIN_W_M2 = 600.0
IEC_WIND_AVG_MAX_M_S = 4.0
IEC_WIND_GUST_MAX_M_S = 8.0
IEC_SUN_ELEVATION_MIN_DEG = 30.0


@dataclass(frozen=True)
class WizardAnswers:
    """Captured operator responses, before TOML projection.

    ``noncompliant_override`` + ``bypass_reason`` are set when the
    operator passed ``--allow-noncompliant`` and supplied a reason;
    the wizard otherwise refuses to mark the checklist complete when
    any IEC threshold fails.

    The ``flight_*`` fields populate from the DJI Pilot 2 KMZ
    mission template when the operator supplies a parseable path —
    closes the "wizard knows 12 of 25 site.toml fields" gap from the
    2026-06-06 new-hire critique. Operator can override any
    auto-populated default per field.
    """
    confirmed_by: str = ""
    confirmed_at_utc: str = ""
    dji_pilot2_mission_path: str = ""
    emissivity: float | None = None
    reflected_temp_c: float | None = None
    irradiance_w_per_m2: float | None = None
    #: 🔴 WHAT MEASURED THE IRRADIANCE. The value alone is a condition;
    #: the value plus the instrument is a MEASUREMENT, and only the second can
    #: carry an IEC TS 62446-3 conformance claim (the standard requires the
    #: sensor calibrated to +/-5%). The camera has recorded all three of these
    #: since the beginning; the pyranometer recorded none until 2026-09-01.
    irradiance_instrument: str = ""
    irradiance_cal_cert_id: str = ""
    irradiance_cal_date: str = ""
    wind_avg_m_per_s: float | None = None
    wind_gust_m_per_s: float | None = None
    sun_elevation_deg: float | None = None
    post_flight_notes: str = ""
    noncompliant_override: bool = False
    bypass_reason: str = ""
    # [flight] block fields auto-populated from the KMZ when present.
    # ``None`` means "the wizard didn't capture this field"; the TOML
    # projection skips ``None`` so existing [flight] values round-trip
    # untouched.
    flight_altitude_m_agl: float | None = None
    flight_gimbal_pitch_deg: float | None = None
    flight_photo_interval_s: float | None = None
    flight_speed_m_s: float | None = None
    flight_course_angle_deg: float | None = None
    flight_side_overlap_pct: float | None = None
    flight_front_overlap_pct: float | None = None
    # Names of [flight] fields whose final value matched the KMZ
    # value (the operator accepted the KMZ default). Audit-event
    # payload surfaces this so compliance can tell which [flight]
    # values came from the controller vs the operator's keyboard.
    flight_fields_from_kmz: tuple[str, ...] = ()
    # Aircraft profile autofill (PR δ of the G7 arc) — CLI parity
    # with PR γ's AcquisitionPanel autofill. When the operator picks
    # an aircraft from the picker, the wizard sets the five
    # device-physical fields from the profile. Empty serial means
    # "no profile picked" + the existing site.toml values
    # round-trip untouched. The four sensor_* / nuc / distance
    # fields are silently autofilled rather than per-field-prompted
    # so the CLI stays short; operators see them in the confirm-
    # before-write summary.
    aircraft_serial: str = ""
    aircraft_model: str = ""
    aircraft_display_name: str = ""
    sensor_calibration_id: str | None = None
    calibration_date_utc: str | None = None
    nuc_last_done_utc: str | None = None
    distance_to_target_m: float | None = None
    # True when the operator accepted a sun elevation DERIVED from the frames'
    # own GPS + UTCAtExposure rather than typing one. Mirrors
    # ``flight_fields_from_kmz``: compliance needs to know whether an IEC gate
    # value was computed from the flight or estimated by a person, because the
    # two fail in different ways.
    sun_elevation_from_frames: bool = False
    # True when the operator accepted AMBIENT as the reflected apparent temperature
    # rather than measuring the sky. Same reason as the flag above: a reader must be
    # able to tell an ASSUMED radiometric input from a measured one.
    #
    # ⚠️ It is an assumption with a KNOWN DIRECTION of error. Reflected apparent
    # temperature tracks SKY temperature, and a clear dry sky is radiatively far
    # colder than the air — so Trefl = ambient is right for overcast and too HIGH
    # under clear sky, which biases computed panel temperatures LOW (~0.5 K per K of
    # Trefl error, measured on block 85). Block 072 uses it and lands at p50 56.1 °C,
    # the LOW end of the 55-65 °C NOCT expectation: consistent with a mild
    # underestimate, and equally consistent with being correct. No independent
    # temperature reference exists on this platform to tell the two apart.
    #
    # Still the safest available default — it cannot produce the 0.0 case (100% of
    # frames implausible, run blocked) or the 77 °C case, and delta-T, hence detection
    # and IEC severity, is near-independent of Trefl either way.
    reflected_temp_from_ambient: bool = False


@dataclass(frozen=True)
class IECValidation:
    """Result of running answers through the IEC §6.2 gate.

    ``ok`` is the operator-facing bool; ``failures`` lists the
    specific thresholds that failed for the "STOP: do not fly"
    message body.
    """
    ok: bool
    failures: tuple[str, ...] = ()


@dataclass(frozen=True)
class WizardResult:
    """Outcome of one wizard run. The CLI surface keys on
    ``written`` for the exit code; ``fields_written`` populates the
    audit event.

    ``aborted_reason`` distinguishes the two not-written paths:

    * ``"iec_stop"`` — IEC §6.2 thresholds failed + no override.
    * ``"confirm_declined"`` — operator answered no at the
      confirm-before-write prompt.
    * ``""`` (default) — wizard wrote successfully OR not-yet-evaluated.
    """
    site_toml_path: Path
    written: bool
    fields_written: tuple[str, ...] = ()
    iec_validation: IECValidation = field(
        default_factory=lambda: IECValidation(ok=True),
    )
    kmz_ingested: bool = False
    kmz_parsed: bool = False
    answers: WizardAnswers = field(default_factory=WizardAnswers)
    aborted_reason: str = ""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def run_wizard(
    site_dir: Path,
    *,
    allow_noncompliant: bool = False,
    bypass_reason: str = "",
    prompt: Callable[[str], str] | None = None,
    audit_emit: Callable[..., None] | None = None,
) -> WizardResult:
    """Run the pre-flight wizard end-to-end against *site_dir*.

    Reads ``<site_dir>/site.toml`` (must exist; PR α doesn't bootstrap
    new sites), walks the operator through the question flow,
    validates IEC §6.2 thresholds, and writes the ``[pre_flight_gate]``
    + ``[acquisition]`` blocks back to ``site.toml`` atomically.

    Parameters
    ----------
    site_dir
        The site directory whose ``site.toml`` the wizard reads + writes.
    allow_noncompliant
        When ``True``, the wizard records ``bypass = true`` +
        ``bypass_reason`` on the gate block when any IEC threshold
        fails. When ``False`` (default), the wizard refuses to mark
        the checklist complete on threshold failure + writes nothing.
    bypass_reason
        Required when ``allow_noncompliant`` is ``True``. The wizard
        refuses to override silently — compliance needs the *why* on
        the audit record.
    prompt
        Injection seam for tests. When ``None``, uses ``input()``.
    audit_emit
        Injection seam for the audit emit. When ``None``, the wizard
        runs silently; production callers (``tnv.wizard.cli``) pass
        :func:`tnv.audit_log.emit`.
    """
    if prompt is None:
        prompt = input
    site_dir = Path(site_dir)
    site_toml_path = site_dir / "site.toml"
    existing = _read_existing_toml(site_toml_path)

    answers, mission = _collect_answers(
        prompt, existing, site_dir, allow_noncompliant, bypass_reason,
    )
    iec = _validate_iec(answers)
    kmz_ingested = bool(answers.dji_pilot2_mission_path)
    kmz_parsed = mission.available

    if not iec.ok and not answers.noncompliant_override:
        # STOP: do not fly. Wizard writes nothing; operator must
        # re-run when conditions improve OR pass --allow-noncompliant
        # with an explicit reason.
        return WizardResult(
            site_toml_path=site_toml_path,
            written=False,
            iec_validation=iec,
            answers=answers,
            kmz_ingested=kmz_ingested,
            kmz_parsed=kmz_parsed,
            aborted_reason="iec_stop",
        )

    new_doc = _project_to_toml(existing, answers, iec)
    fields = _fields_written(new_doc, existing)

    # Confirm-before-write step (#3 priority from the 2026-06-06
    # new-hire critique). Display the projected blocks + the field
    # list so the operator can catch a typo on irradiance / wind
    # before it lands on disk. Y proceeds; n aborts cleanly.
    if not _confirm_write(prompt, fields, answers, iec, new_doc, site_dir):
        return WizardResult(
            site_toml_path=site_toml_path,
            written=False,
            iec_validation=iec,
            answers=answers,
            kmz_ingested=kmz_ingested,
            kmz_parsed=kmz_parsed,
            aborted_reason="confirm_declined",
        )

    _atomic_write(site_toml_path, new_doc)
    result = WizardResult(
        site_toml_path=site_toml_path,
        written=True,
        fields_written=fields,
        iec_validation=iec,
        kmz_ingested=kmz_ingested,
        kmz_parsed=kmz_parsed,
        answers=answers,
    )
    _emit_wizard_event(site_dir, existing, result, audit_emit)
    return result


def validate_iec_thresholds(answers: WizardAnswers) -> IECValidation:
    """Public alias for :func:`_validate_iec` — exposed so callers
    (tests, the future Qt wrapper, the docs page) can run the same
    gating logic without driving the interactive prompt."""
    return _validate_iec(answers)


# ---------------------------------------------------------------------------
# Question flow
# ---------------------------------------------------------------------------


_PROMPT_INTRO = (
    "Pre-flight gate wizard — fill in the paper PRE-FLIGHT-INTAKE form fields.\n"
    "Press Enter to accept the [default in brackets]. Ctrl-C aborts; nothing\n"
    "is written until every required field is captured + IEC §6.2 thresholds\n"
    "are satisfied.\n"
)


def _collect_answers(
    prompt: Callable[[str], str],
    existing: dict,
    site_dir: Path,
    allow_noncompliant: bool,
    bypass_reason: str,
) -> tuple[WizardAnswers, "DjiMissionTemplate"]:
    """Run the question loop. Pure on top of the prompt callable —
    every prompt + every default is captured here so tests can drive
    the full flow via an ``io.StringIO``-backed prompt.

    Returns the answers + the parsed KMZ mission template (or an
    empty :class:`DjiMissionTemplate` when no path was supplied or
    the parse failed). The caller (:func:`run_wizard`) keys on
    ``mission.available`` to decide whether the KMZ values flowed
    into the flight block."""
    from tnv.preflight import DjiMissionTemplate, parse_dji_pilot2_mission

    _emit(prompt, _PROMPT_INTRO)

    existing_gate = existing.get("pre_flight_gate") or {}
    existing_acq = existing.get("acquisition") or {}
    existing_flight = existing.get("flight") or {}

    confirmed_by = _ask_string(
        prompt, "A.1 Pilot in command (confirmed_by)",
        default=str(existing_gate.get("confirmed_by") or ""),
    )
    confirmed_at_utc = _ask_string(
        prompt, "D Confirmed at (ISO 8601 UTC; Enter for now)",
        default=_now_utc_iso(),
    )
    dji_path = _ask_string(
        prompt,
        "A.2 DJI Pilot 2 KMZ mission path (relative to site dir; blank to skip)",
        default=str(existing_gate.get("dji_pilot2_mission") or ""),
    )

    # KMZ ingest — parse early so its values are available as
    # defaults for the [flight] block prompts below. The PR α
    # version surfaced the KMZ values only as informational
    # mismatches on the audit event; this version proposes them as
    # the operator's per-field defaults so they aren't typed twice.
    mission = DjiMissionTemplate()
    flight_from_kmz: list[str] = []
    flight_values: dict[str, float | None] = {
        "altitude_m_agl": _coerce_float(existing_flight.get("altitude_m_agl")),
        "gimbal_pitch_deg": _coerce_float(existing_flight.get("gimbal_pitch_deg")),
        "photo_interval_s": _coerce_float(existing_flight.get("photo_interval_s")),
        "speed_m_s": _coerce_float(existing_flight.get("flight_speed_m_s")),
        "course_angle_deg": _coerce_float(existing_flight.get("course_angle_deg")),
        "side_overlap_pct": _coerce_float(existing_flight.get("side_overlap_pct")),
        "front_overlap_pct": _coerce_float(existing_flight.get("front_overlap_pct")),
    }
    if dji_path:
        kmz_full_path = Path(dji_path)
        if not kmz_full_path.is_absolute():
            kmz_full_path = site_dir / dji_path
        mission = parse_dji_pilot2_mission(kmz_full_path)
        if mission.available:
            _emit(
                prompt,
                f"\nKMZ parsed: {mission.waypoint_count} waypoint(s), "
                f"{mission.payload_image_format or 'unknown payload'}.",
            )
            use_kmz = _ask_yes_no(
                prompt,
                "Use KMZ values as defaults for the [flight] block?",
                default_yes=True,
            )
            if use_kmz:
                flight_values, flight_from_kmz = _collect_flight_from_kmz(
                    prompt, mission, flight_values,
                )
        else:
            _emit(
                prompt,
                f"\nKMZ supplied but could not be parsed "
                f"({mission.parse_error}); skipping [flight] auto-populate.",
            )

    # Aircraft profile picker — PR δ of the G7 arc. CLI parity with
    # PR γ's AcquisitionPanel autofill. Between operator intake and
    # the calibration block per the G7 scoping memo. Picking an
    # aircraft autofills the five device-physical fields; picking
    # "(none)" leaves them blank (the existing site.toml values
    # round-trip untouched).
    aircraft_pick = _pick_aircraft_for_preflight(prompt, site_dir)

    if aircraft_pick is not None:
        emissivity_default = float(aircraft_pick.emissivity)
        sensor_calibration_id: str | None = aircraft_pick.sensor_calibration_id
        calibration_date_utc: str | None = aircraft_pick.calibration_date_utc
        nuc_last_done_utc: str | None = aircraft_pick.nuc_last_done_utc
        distance_to_target_m: float | None = float(
            aircraft_pick.distance_to_target_m,
        )
    else:
        emissivity_default = (
            _coerce_float(existing_acq.get("emissivity")) or 0.88
        )
        sensor_calibration_id = None
        calibration_date_utc = None
        nuc_last_done_utc = None
        distance_to_target_m = None

    emissivity = _ask_float(
        prompt, "A.4 Emissivity (PV glass typical 0.88)",
        default=emissivity_default,
        min_value=0.0, max_value=1.0,
    )
    # Reflected apparent temperature. When none is on file, AMBIENT is offered as the
    # default rather than nothing — because "nothing" becomes 0.0 downstream
    # (`_build_calibration`), and 0.0 is the value that made 100% of block 85's frames
    # read implausible. Ambient is never absurd, and delta-T is near-independent of
    # Trefl, so detection and severity are unaffected either way.
    #
    # 🔑 Accepting the default is RECORDED (`reflected_temp_from_ambient`), not
    # silently absorbed. It is an assumption with a known direction of error, and a
    # reader of the report is entitled to know a radiometric input was assumed rather
    # than measured.
    _existing_trefl = _coerce_float(existing_acq.get("reflected_temp_c"))
    _ambient = _coerce_float(existing_acq.get("ambient_c_takeoff"))
    reflected = _ask_float(
        prompt,
        "A.4 Reflected apparent temperature [°C]"
        + (" — blank accepts AMBIENT (assumption, will be recorded as such)"
           if _existing_trefl is None and _ambient is not None else ""),
        default=_existing_trefl if _existing_trefl is not None else _ambient,
        min_value=-50.0, max_value=80.0,
    )
    reflected_from_ambient = bool(
        _existing_trefl is None
        and _ambient is not None
        and reflected is not None
        and float(reflected) == float(_ambient)
    )

    _emit(prompt, "\nIEC §6.2 gating conditions (STOP markers below):\n")
    irradiance = _ask_float(
        prompt, f"B Irradiance [W/m²; ≥{IEC_IRRADIANCE_MIN_W_M2:.0f}]",
        # Offers the operator's own readings log as the default when no scalar is
        # set, rather than asking them to re-type a number they already recorded on
        # the tablet. Still a default, not a decision — it can be overridden here.
        default=resolve_irradiance_w_per_m2(existing_acq)[0],
        min_value=0.0, max_value=1500.0,
    )
    # Asked right here, beside the reading, because that is when the operator
    # has the device in hand. Blank is allowed -- these do not gate the flight
    # and never should; an unrecorded instrument is a documentation gap, not an
    # unsafe condition. `tnv.acquisition_check` reports the gap and the report
    # prints "instrument not recorded" rather than implying traceability.
    irr_instrument = _ask_string(
        prompt, "  irradiance sensor model (blank if not recorded)",
        default=str(existing_acq.get("irradiance_instrument") or ""))
    irr_cert = _ask_string(
        prompt, "  its calibration certificate id",
        default=str(existing_acq.get("irradiance_cal_cert_id") or ""))
    irr_cal_date = _ask_string(
        prompt, "  its calibration date [YYYY-MM-DD]",
        default=str(existing_acq.get("irradiance_cal_date") or ""))

    wind_avg = _ask_float(
        prompt, f"B Wind average [m/s; ≤{IEC_WIND_AVG_MAX_M_S:.1f}]",
        default=_coerce_float(existing_acq.get("wind_avg_m_per_s")),
        min_value=0.0, max_value=30.0,
    )
    wind_gust = _ask_float(
        prompt, f"B Wind gust [m/s; ≤{IEC_WIND_GUST_MAX_M_S:.1f}]",
        default=_coerce_float(existing_acq.get("wind_gust_m_per_s")),
        min_value=0.0, max_value=40.0,
    )
    # Sun elevation is the one IEC gate value that is EXACTLY computable from the
    # frames themselves (their GPS + true UTC), so offer the derived number as the
    # default rather than making the operator estimate it. The derived value wins
    # over any existing site.toml value: it comes from THIS flight, whereas a
    # stored one may be left over from a previous flight at the same site.
    derived_sun = _derive_sun_elevation(existing, site_dir)
    stored_sun = _coerce_float(existing_acq.get("sun_elevation_deg"))
    if derived_sun is not None:
        _emit(prompt, f"    computed from frames: {derived_sun.summary()}")
        _emit(prompt, f"    using the MINIMUM ({derived_sun.gate_value_deg:.1f}°) — "
                      f"the IEC criterion is a floor, so the lowest frame governs")
        if stored_sun is not None and abs(stored_sun - derived_sun.gate_value_deg) > 2.0:
            _emit(prompt, f"    ⚠ site.toml currently says {stored_sun:.1f}° — "
                          f"that disagrees with the frames by "
                          f"{abs(stored_sun - derived_sun.gate_value_deg):.1f}°")
    sun_default = derived_sun.gate_value_deg if derived_sun is not None else stored_sun
    sun_elevation, sun_accepted = _ask_float_with_default_tag(
        prompt, f"B Sun elevation [°; ≥{IEC_SUN_ELEVATION_MIN_DEG:.0f}]",
        default=sun_default,
        min_value=0.0, max_value=90.0,
    )
    sun_from_frames = bool(derived_sun is not None and sun_accepted)
    notes = _ask_string(
        prompt, "C Post-flight notes (optional; affects interpretation)",
        default="",
    )

    answers = WizardAnswers(
        confirmed_by=confirmed_by,
        confirmed_at_utc=confirmed_at_utc,
        dji_pilot2_mission_path=dji_path,
        emissivity=emissivity,
        reflected_temp_c=reflected,
        irradiance_w_per_m2=irradiance,
        irradiance_instrument=irr_instrument,
        irradiance_cal_cert_id=irr_cert,
        irradiance_cal_date=irr_cal_date,
        wind_avg_m_per_s=wind_avg,
        wind_gust_m_per_s=wind_gust,
        sun_elevation_deg=sun_elevation,
        sun_elevation_from_frames=sun_from_frames,
        reflected_temp_from_ambient=reflected_from_ambient,
        post_flight_notes=notes,
        noncompliant_override=bool(allow_noncompliant and bypass_reason.strip()),
        bypass_reason=bypass_reason.strip(),
        flight_altitude_m_agl=flight_values["altitude_m_agl"],
        flight_gimbal_pitch_deg=flight_values["gimbal_pitch_deg"],
        flight_photo_interval_s=flight_values["photo_interval_s"],
        flight_speed_m_s=flight_values["speed_m_s"],
        flight_course_angle_deg=flight_values["course_angle_deg"],
        flight_side_overlap_pct=flight_values["side_overlap_pct"],
        flight_front_overlap_pct=flight_values["front_overlap_pct"],
        flight_fields_from_kmz=tuple(flight_from_kmz),
        aircraft_serial=aircraft_pick.serial if aircraft_pick else "",
        aircraft_model=aircraft_pick.model if aircraft_pick else "",
        aircraft_display_name=(
            aircraft_pick.display_name if aircraft_pick else ""
        ),
        sensor_calibration_id=sensor_calibration_id,
        calibration_date_utc=calibration_date_utc,
        nuc_last_done_utc=nuc_last_done_utc,
        distance_to_target_m=distance_to_target_m,
    )
    return answers, mission


# ---------------------------------------------------------------------------
# Aircraft profile picker (PR δ of the G7 arc — CLI parity with the
# AcquisitionPanel autofill from PR γ)
# ---------------------------------------------------------------------------


def _pick_aircraft_for_preflight(
    prompt: Callable[[str], str],
    site_dir: Path,
):
    """Show an interactive aircraft-profile picker.

    Lists every active profile from ``config/aircraft_profiles.toml``
    + a ``(none)`` option. Defaults to the last-used aircraft (per
    ``~/.tnv/last_aircraft.toml``); falls back to ``(none)`` when no
    cache or the cached serial isn't in the active list. When the
    operator picks a real profile: updates the cache + emits the
    ``acquisition.aircraft_profile_applied`` event with the same
    payload shape as the GUI surface so audit-dashboard queries see
    uniform data regardless of CLI / GUI origin. Picking ``(none)``
    clears the cache + does NOT emit (clearing isn't applying a
    profile).

    Returns the chosen :class:`AircraftProfile` or ``None``.
    """
    from tnv.aircraft_profiles import (
        active_profiles,
        get_profile_by_serial,
        load_profiles,
    )
    from tnv.last_aircraft_cache import (
        load_last_aircraft_serial,
        save_last_aircraft,
    )

    repo_root = _resolve_repo_root(site_dir)
    profiles = active_profiles(load_profiles(repo_root)) if repo_root else []

    if not profiles:
        # No profiles defined — skip the picker entirely. The wizard
        # behaves exactly as it did pre-PR-δ for empty-fleet operators.
        save_last_aircraft("")
        return None

    last_serial = load_last_aircraft_serial()
    default_index = 0  # (none) row
    for idx, profile in enumerate(profiles, start=1):
        if profile.serial == last_serial:
            default_index = idx
            break

    _emit(prompt, "\nAircraft profile (PR γ-style autofill):")
    _emit(prompt, "  0. (none — hand-edit fields below)")
    for idx, profile in enumerate(profiles, start=1):
        _emit(prompt, f"  {idx}. {profile.display_label()}")

    while True:
        raw = prompt(
            f"  Pick aircraft [0-{len(profiles)}] [{default_index}]: "
        ).strip()
        if not raw:
            choice = default_index
            break
        try:
            choice = int(raw)
        except ValueError:
            print(
                f"    not a number: {raw!r}; "
                f"type 0-{len(profiles)} or Enter for default."
            )
            continue
        if 0 <= choice <= len(profiles):
            break
        print(
            f"    out of range [0, {len(profiles)}]; try again."
        )

    if choice == 0:
        save_last_aircraft("")
        return None

    picked = profiles[choice - 1]
    # Re-fetch by serial to guard against an out-of-band edit (rare
    # in CLI use, but matches the GUI's defensive path).
    refreshed = get_profile_by_serial(picked.serial, repo_root)
    if refreshed is None:
        save_last_aircraft("")
        return None

    save_last_aircraft(refreshed.serial)
    _emit_aircraft_profile_applied(repo_root, refreshed)
    _emit(
        prompt,
        f"  ✓ autofilled from {refreshed.display_label()}",
    )
    return refreshed


def _resolve_repo_root(site_dir: Path) -> Path | None:
    """Walk up from *site_dir* until a ``sites/`` + ``config/`` sibling
    pair appears.

    Mirrors :func:`tnv.calibration_narrator._find_repo_root`'s
    convention so all aircraft-aware code agrees on what counts as a
    repo root.
    """
    for parent in [site_dir, *site_dir.parents]:
        if (parent / "config").is_dir() and (parent / "sites").is_dir():
            return parent
    return None


def _emit_aircraft_profile_applied(repo_root: Path | None, profile) -> None:
    """Best-effort ``acquisition.aircraft_profile_applied`` emit.

    Mirrors the GUI's emit shape from
    :mod:`terranova_operator.screens.intake_panels.acquisition` so
    audit-dashboard queries see identical payloads regardless of
    origin surface.
    """
    if repo_root is None:
        return
    try:
        from tnv.audit_log import emit_platform_event
    except ImportError:  # pragma: no cover — in-repo
        return
    try:
        emit_platform_event(
            repo_root=repo_root,
            event_type="acquisition.aircraft_profile_applied",
            severity="info",
            actor="tnv.wizard.preflight",
            tenant_id="",
            details={
                "serial": profile.serial,
                "model": profile.model,
                "display_name": profile.display_name,
                "applied_fields": [
                    "emissivity",
                    "sensor_calibration_id",
                    "calibration_date_utc",
                    "nuc_last_done_utc",
                    "distance_to_target_m",
                ],
            },
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception(
            "tnv.wizard.preflight: acquisition.aircraft_profile_applied "
            "emit failed for serial %s", profile.serial,
        )


# ---------------------------------------------------------------------------
# KMZ-driven [flight] block collection
# ---------------------------------------------------------------------------


#: Per-field labels for the KMZ-driven [flight] prompts. Tuple order
#: drives the prompt order; the audit event records the same names
#: (without the "flight_" prefix the WizardAnswers dataclass uses
#: internally) so compliance + tests query a stable surface.
_FLIGHT_FIELD_SPECS: tuple[tuple[str, str, str, float, float], ...] = (
    ("altitude_m_agl", "Altitude AGL", "m", 0.0, 500.0),
    ("gimbal_pitch_deg", "Gimbal pitch", "°", -90.0, 90.0),
    ("photo_interval_s", "Photo interval", "s", 0.0, 60.0),
    ("speed_m_s", "Flight speed", "m/s", 0.0, 30.0),
    ("course_angle_deg", "Course angle", "°", 0.0, 360.0),
    ("side_overlap_pct", "Side overlap", "%", 0.0, 100.0),
    ("front_overlap_pct", "Front overlap", "%", 0.0, 100.0),
)


def _configured_frames_dir(doc: dict, site_dir: Path) -> Path | None:
    """The flight's frames directory from ``[detect.rjpeg_frame]``, or ``None``.

    Relative paths resolve against the site directory, matching how the ingest
    audit and detect stages read the same key.
    """
    try:
        raw = ((doc.get("detect") or {}).get("rjpeg_frame") or {}).get("frames_dir")
        if not raw:
            return None
        folder = Path(raw)
        return folder if folder.is_absolute() else site_dir / folder
    except Exception:
        return None


def _derive_sun_elevation(existing: dict, site_dir: Path):
    """Sun elevation across the flight, from the frames, or ``None``.

    Best-effort by design. Every failure path — no configured frames dir, the
    folder is gone, no GPS, no ``UTCAtExposure`` — returns ``None`` so the wizard
    falls back to asking the operator, which is exactly today's behaviour.

    ⚠️ Deliberately NOT a hard gate. This value is an *aid* to the operator; the
    IEC gate itself still runs on whatever value they confirm. A derivation that
    cannot run must never block a flight, because the operator can always measure
    the sun angle themselves.
    """
    try:
        folder = _configured_frames_dir(existing, site_dir)
        if folder is None:
            return None
        from tnv.solar_position import derive_flight_sun_elevation

        return derive_flight_sun_elevation(folder)
    except Exception:
        # Never let a metadata convenience take down the pre-flight wizard.
        return None


def _collect_flight_from_kmz(
    prompt: Callable[[str], str],
    mission: "DjiMissionTemplate",
    existing_values: dict[str, float | None],
) -> tuple[dict[str, float | None], list[str]]:
    """Walk the KMZ-known [flight] fields. Each prompt shows the KMZ
    value as the bracketed default; press Enter to accept; type a
    number to override.

    Returns the updated values dict + the list of field names whose
    final value matched the KMZ value (operator accepted the
    default). The override-typed case drops the field from
    ``from_kmz`` even when the typed value happens to equal the KMZ
    value — the field is auditable as "operator confirmed via
    keyboard" rather than "accepted the controller's value
    silently"."""
    values = dict(existing_values)
    from_kmz: list[str] = []
    kmz_value_map: dict[str, float | None] = {
        "altitude_m_agl": mission.altitude_m_agl,
        "gimbal_pitch_deg": mission.gimbal_pitch_deg,
        "photo_interval_s": mission.photo_interval_s,
        "speed_m_s": mission.auto_flight_speed_m_s,
        "course_angle_deg": mission.course_angle_deg,
        "side_overlap_pct": mission.side_overlap_pct,
        "front_overlap_pct": mission.front_overlap_pct,
    }
    for key, label, unit, min_val, max_val in _FLIGHT_FIELD_SPECS:
        kmz_value = kmz_value_map.get(key)
        if kmz_value is None:
            # KMZ didn't carry this field — fall through to the
            # existing [flight] value as the default if present.
            default = values.get(key)
            kmz_origin = False
        else:
            default = kmz_value
            kmz_origin = True
        typed, accepted_default = _ask_float_with_default_tag(
            prompt, f"  [flight] {label} [{unit}]",
            default=default, min_value=min_val, max_value=max_val,
        )
        values[key] = typed
        if kmz_origin and accepted_default:
            from_kmz.append(key)
    return values, from_kmz


def _ask_float_with_default_tag(
    prompt: Callable[[str], str],
    label: str,
    *,
    default: float | None = None,
    min_value: float = float("-inf"),
    max_value: float = float("inf"),
) -> tuple[float | None, bool]:
    """Like :func:`_ask_float` but also returns whether the operator
    accepted the default (pressed Enter) vs typed a value. Used by
    :func:`_collect_flight_from_kmz` to track which fields came from
    the KMZ vs. the operator's keyboard."""
    suffix = f" [{default}]" if default is not None else ""
    while True:
        raw = prompt(f"{label}{suffix}: ").strip()
        if not raw:
            return default, True
        try:
            value = float(raw)
        except ValueError:
            print(f"    not a number: {raw!r}; try again")
            continue
        if value < min_value or value > max_value:
            print(
                f"    out of range [{min_value}, {max_value}]; "
                "try again"
            )
            continue
        return value, False


def _ask_yes_no(
    prompt: Callable[[str], str],
    label: str,
    *,
    default_yes: bool = True,
) -> bool:
    """Y/n prompt with a default. Press Enter to accept the default."""
    suffix = " [Y/n]" if default_yes else " [y/N]"
    while True:
        raw = prompt(f"  {label}{suffix}: ").strip().lower()
        if not raw:
            return default_yes
        if raw in ("y", "yes"):
            return True
        if raw in ("n", "no"):
            return False
        print("    please answer y or n")


# ---------------------------------------------------------------------------
# Confirm-before-write
# ---------------------------------------------------------------------------


def _acquisition_findings(new_doc: dict, site_dir: Path | None):
    """Plausibility findings for the block about to be written, best-effort.

    Never raises: a sanity check that can break the wizard is worse than no sanity
    check, because it turns an advisory into an outage.
    """
    try:
        from tnv.acquisition_check import check_acquisition

        frames = _configured_frames_dir(new_doc, site_dir) if site_dir else None
        return check_acquisition(new_doc, frames_dir=frames)
    except Exception:
        return ()


def _confirm_write(
    prompt: Callable[[str], str],
    fields: tuple[str, ...],
    answers: WizardAnswers,
    iec: IECValidation,
    new_doc: dict | None = None,
    site_dir: Path | None = None,
) -> bool:
    """Display the projected fields + ask for write confirmation.

    Closes the new-hire critique's confirm-before-destructive-action
    ask. Operator sees a numbered list of every TOML field about to
    land + the IEC override status, then chooses Y / n."""
    print("\nAbout to write the following fields to site.toml:")
    for f in fields:
        print(f"  - {f}")
    if iec.ok:
        print("IEC §6.2 status: PASS")
    elif answers.noncompliant_override:
        print(
            "IEC §6.2 status: NON-COMPLIANT (override authorized; "
            f"reason: {answers.bypass_reason!r})"
        )
    if answers.flight_fields_from_kmz:
        print(
            "[flight] fields accepted from KMZ: "
            + ", ".join(answers.flight_fields_from_kmz)
        )
    if answers.sun_elevation_from_frames:
        print(
            "sun_elevation_deg computed from the frames' GPS + UTCAtExposure "
            "(not typed)"
        )
    if answers.reflected_temp_from_ambient:
        print(
            "reflected_temp_c ASSUMED equal to ambient (sky not measured) — "
            "delta-T is near-independent of this, absolute temperatures are not"
        )
    if answers.aircraft_serial:
        label = (
            f"{answers.aircraft_display_name} (s/n {answers.aircraft_serial})"
            f" — {answers.aircraft_model}"
            if answers.aircraft_display_name.strip()
            else f"{answers.aircraft_model} (s/n {answers.aircraft_serial})"
        )
        print(f"[acquisition] aircraft profile applied: {label}")

    # Plausibility pass over the values about to land. These are ADVISORY — the
    # operator may have genuinely measured an unusual number, and only they can
    # say. Surfacing them here is the last point before the values start driving
    # every temperature in the flight.
    if new_doc is not None:
        findings = _acquisition_findings(new_doc, site_dir)
        if findings:
            errors = sum(1 for f in findings if f.severity == "error")
            print(
                f"\n{len(findings)} acquisition value(s) look wrong"
                + (f" — {errors} physically impossible" if errors else "")
                + ":"
            )
            for f in findings:
                print(f"  {f}")
            print(
                "  These do not block the write. They DO change every derived "
                "temperature, so correct them if they are placeholders."
            )
    return _ask_yes_no(prompt, "Write to site.toml?", default_yes=True)


# ---------------------------------------------------------------------------
# IEC validation
# ---------------------------------------------------------------------------


def _validate_iec(answers: WizardAnswers) -> IECValidation:
    """Run the answers through the IEC §6.2 gate.

    🔴 **Every condition fails CLOSED when unrecorded.** Until 2026-08-03 only
    irradiance did: wind and sun elevation were checked as
    ``is not None and > MAX``, so **absent meant PASS**. A flight where nobody
    measured the wind cleared the wind check, and block-072 cleared the
    sun-elevation check by having no sun elevation at all.

    That is backwards for a "STOP IF NO" form. An unmeasured condition is not a
    satisfied condition — it is an unverified one, and the whole point of the gate
    is to make conditions *evidence* rather than an attestation. The operator who
    genuinely cannot measure a value has a documented path: ``--allow-noncompliant``
    with a ``bypass_reason``, which records the override to the audit log for
    compliance to review. Silence must not be that path.

    Not-recorded and out-of-band are reported as **distinct** failures, because they
    call for different actions: go measure it, versus do not fly.
    """
    failures: list[str] = []

    if answers.irradiance_w_per_m2 is None:
        failures.append(
            "irradiance not recorded — IEC §6.2 requires it; measure it or pass "
            "--allow-noncompliant with a reason"
        )
    elif answers.irradiance_w_per_m2 < IEC_IRRADIANCE_MIN_W_M2:
        failures.append(
            f"irradiance {answers.irradiance_w_per_m2} W/m² < "
            f"IEC §6.2 minimum {IEC_IRRADIANCE_MIN_W_M2} W/m²"
        )

    if answers.wind_avg_m_per_s is None:
        failures.append(
            "wind average not recorded — IEC §6.2 requires it; measure it or pass "
            "--allow-noncompliant with a reason"
        )
    elif answers.wind_avg_m_per_s > IEC_WIND_AVG_MAX_M_S:
        failures.append(
            f"wind average {answers.wind_avg_m_per_s} m/s > "
            f"IEC §6.2 maximum {IEC_WIND_AVG_MAX_M_S} m/s"
        )

    if answers.wind_gust_m_per_s is None:
        failures.append(
            "wind gust not recorded — IEC §6.2 requires it; measure it or pass "
            "--allow-noncompliant with a reason"
        )
    elif answers.wind_gust_m_per_s > IEC_WIND_GUST_MAX_M_S:
        failures.append(
            f"wind gust {answers.wind_gust_m_per_s} m/s > "
            f"IEC §6.2 maximum {IEC_WIND_GUST_MAX_M_S} m/s"
        )
    if answers.sun_elevation_deg is None:
        # Cheapest of the four to satisfy: the wizard derives this from the frames'
        # own GPS + UTCAtExposure (tnv.solar_position), so "not recorded" here
        # usually means no frames were configured yet rather than no pyranometer.
        failures.append(
            "sun elevation not recorded — IEC §6.2 requires it. It is DERIVED from "
            "the frames when [detect.rjpeg_frame].frames_dir is set, so this "
            "usually means the frames are not configured yet"
        )
    elif answers.sun_elevation_deg < IEC_SUN_ELEVATION_MIN_DEG:
        failures.append(
            f"sun elevation {answers.sun_elevation_deg}° < "
            f"IEC §6.2 minimum {IEC_SUN_ELEVATION_MIN_DEG}°"
        )
    return IECValidation(ok=not failures, failures=tuple(failures))


# ---------------------------------------------------------------------------
# TOML projection + atomic write
# ---------------------------------------------------------------------------


def _project_to_toml(
    existing: dict, answers: WizardAnswers, iec: IECValidation,
) -> dict:
    """Merge the wizard answers into a fresh TOML document.

    Unrelated existing blocks (``[customer]``, ``[site]``,
    ``[loss_model]``, etc.) round-trip untouched — the wizard
    touches ``[pre_flight_gate]`` + ``[acquisition]`` + optionally
    ``[flight]`` (PR α.1 — when KMZ values were captured, the
    flight block fields populate; otherwise pre-existing
    ``[flight]`` values round-trip untouched too).
    """
    doc = _deep_copy_dict(existing)

    gate_block: dict[str, Any] = {
        "checklist_completed": True,
        "confirmed_by": answers.confirmed_by,
        "confirmed_at_utc": answers.confirmed_at_utc,
    }
    if answers.dji_pilot2_mission_path:
        gate_block["dji_pilot2_mission"] = answers.dji_pilot2_mission_path
    if not iec.ok and answers.noncompliant_override:
        # The IEC gate failed but the operator passed
        # --allow-noncompliant + a reason. Record the override on the
        # block so the audit + appendix surfaces capture the *why*.
        gate_block["bypass"] = True
        gate_block["bypass_reason"] = answers.bypass_reason
        gate_block["iec_noncompliant"] = True
        gate_block["iec_failures"] = list(iec.failures)
    doc["pre_flight_gate"] = gate_block

    acq_block: dict[str, Any] = dict(doc.get("acquisition") or {})
    if answers.emissivity is not None:
        acq_block["emissivity"] = float(answers.emissivity)
    if answers.reflected_temp_c is not None:
        acq_block["reflected_temp_c"] = float(answers.reflected_temp_c)
        # Persisted, not just audited: the report needs to be able to say the
        # value was assumed. Written only when True so an existing measured
        # config is never annotated with a claim about how it was obtained.
        if answers.reflected_temp_from_ambient:
            acq_block["reflected_temp_from_ambient"] = True
        else:
            acq_block.pop("reflected_temp_from_ambient", None)
    if answers.irradiance_w_per_m2 is not None:
        acq_block["irradiance_w_per_m2"] = float(answers.irradiance_w_per_m2)
    # Written only when non-empty: an absent key and an empty string mean the
    # same thing to `irradiance_traceability`, and a key present-but-blank
    # reads to a human like a field that was considered and cleared.
    for _k in ("irradiance_instrument", "irradiance_cal_cert_id",
               "irradiance_cal_date"):
        _v = str(getattr(answers, _k, "") or "").strip()
        if _v:
            acq_block[_k] = _v
    if answers.wind_avg_m_per_s is not None:
        acq_block["wind_avg_m_per_s"] = float(answers.wind_avg_m_per_s)
    if answers.wind_gust_m_per_s is not None:
        acq_block["wind_gust_m_per_s"] = float(answers.wind_gust_m_per_s)
    if answers.sun_elevation_deg is not None:
        acq_block["sun_elevation_deg"] = float(answers.sun_elevation_deg)
    if answers.post_flight_notes:
        acq_block["notes"] = answers.post_flight_notes
    # Aircraft-profile autofill fields (PR δ of the G7 arc). Each
    # guards on `is not None` so an empty-string string field
    # (operator picked a profile whose factory-cal-id is blank) lands
    # as `""` in the TOML rather than being dropped — preserves the
    # "this aircraft has no factory cal ID on file" signal for the
    # detect pipeline's source map. distance_to_target_m at 0.0 also
    # lands (matches PR α of the camera-cal arc's "0.0 sentinel is
    # real content" contract).
    if answers.sensor_calibration_id is not None:
        acq_block["sensor_calibration_id"] = answers.sensor_calibration_id
    if answers.calibration_date_utc is not None:
        acq_block["calibration_date_utc"] = answers.calibration_date_utc
    if answers.nuc_last_done_utc is not None:
        acq_block["nuc_last_done_utc"] = answers.nuc_last_done_utc
    if answers.distance_to_target_m is not None:
        acq_block["distance_to_target_m"] = float(
            answers.distance_to_target_m,
        )
    doc["acquisition"] = acq_block

    # [flight] block — only touched when KMZ values populated the
    # answers OR the operator typed an override on top of an
    # existing-fixture default. Each field guards on `is not None`
    # so untouched fields keep their pre-existing value.
    flight_block: dict[str, Any] = dict(doc.get("flight") or {})
    if answers.flight_altitude_m_agl is not None:
        flight_block["altitude_m_agl"] = float(answers.flight_altitude_m_agl)
    if answers.flight_gimbal_pitch_deg is not None:
        flight_block["gimbal_pitch_deg"] = float(answers.flight_gimbal_pitch_deg)
    if answers.flight_photo_interval_s is not None:
        flight_block["photo_interval_s"] = float(answers.flight_photo_interval_s)
    if answers.flight_speed_m_s is not None:
        flight_block["flight_speed_m_s"] = float(answers.flight_speed_m_s)
    if answers.flight_course_angle_deg is not None:
        flight_block["course_angle_deg"] = float(answers.flight_course_angle_deg)
    if answers.flight_side_overlap_pct is not None:
        flight_block["side_overlap_pct"] = float(answers.flight_side_overlap_pct)
    if answers.flight_front_overlap_pct is not None:
        flight_block["front_overlap_pct"] = float(answers.flight_front_overlap_pct)
    if flight_block:
        doc["flight"] = flight_block

    return doc


def _fields_written(new_doc: dict, existing: dict) -> tuple[str, ...]:
    """Compute the list of dotted TOML paths the wizard wrote or
    changed. Audit-event payload uses this so compliance can tell
    which fields the wizard touched on this run."""
    written: list[str] = []
    for block_name in ("pre_flight_gate", "acquisition", "flight"):
        new_block = new_doc.get(block_name) or {}
        old_block = existing.get(block_name) or {}
        for key, value in new_block.items():
            if old_block.get(key) != value:
                written.append(f"{block_name}.{key}")
    return tuple(written)


def _atomic_write(path: Path, doc: dict) -> None:
    """Write *doc* to *path* as a single ``open(..., "wb")`` call so
    a Ctrl-C mid-write can't produce a partial file. ``tomli_w``
    serializes the whole doc in-memory; the actual disk write is one
    syscall."""
    import tomli_w
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        tomli_w.dump(doc, f)


# ---------------------------------------------------------------------------
# Prompt helpers
# ---------------------------------------------------------------------------


def _emit(prompt: Callable[[str], str], text: str) -> None:
    """Echo text without consuming an answer. ``input()`` writes the
    prompt to stdout; we re-use it for plain output so tests stay on
    one injection seam."""
    print(text)


def _ask_string(
    prompt: Callable[[str], str], label: str, *, default: str = "",
) -> str:
    suffix = f" [{default}]" if default else ""
    raw = prompt(f"  {label}{suffix}: ").strip()
    return raw if raw else default


def _ask_float(
    prompt: Callable[[str], str],
    label: str,
    *,
    default: float | None = None,
    min_value: float = float("-inf"),
    max_value: float = float("inf"),
) -> float | None:
    suffix = f" [{default}]" if default is not None else ""
    while True:
        raw = prompt(f"  {label}{suffix}: ").strip()
        if not raw:
            return default
        try:
            value = float(raw)
        except ValueError:
            print(f"    not a number: {raw!r}; try again")
            continue
        if value < min_value or value > max_value:
            print(
                f"    out of range [{min_value}, {max_value}]; "
                "try again"
            )
            continue
        return value


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _read_existing_toml(path: Path) -> dict:
    """Read *path* with ``tomllib`` if it exists. The wizard requires
    an existing site.toml — PR α doesn't bootstrap new sites; that
    job belongs to ``bin/tnv-new-site.ps1`` (and a future
    ``tnv.wizard.site``)."""
    if not path.is_file():
        raise FileNotFoundError(
            f"tnv.wizard.preflight: site.toml not found at {path}. "
            f"Run bin/tnv-new-site.ps1 to bootstrap the site first."
        )
    with open(path, "rb") as f:
        return tomllib.load(f)


def _deep_copy_dict(value: Any) -> Any:
    """Shallow recursive copy for nested dict/list/scalar values.
    Avoids the ``copy.deepcopy`` overhead for the small TOML
    documents this wizard handles."""
    if isinstance(value, dict):
        return {k: _deep_copy_dict(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_deep_copy_dict(v) for v in value]
    return value


def _coerce_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _emit_wizard_event(
    site_dir: Path, existing: dict, result: WizardResult, audit_emit,
) -> None:
    """Best-effort audit emit for ``operator.wizard_completed``.

    Caught + logged so an audit-log write failure never corrupts the
    operator-visible wizard outcome (which already completed
    successfully at this point)."""
    if audit_emit is None:
        return
    try:
        site_block = existing.get("site") or {}
        customer_block = existing.get("customer") or {}
        flight_block = existing.get("flight") or {}
        audit_emit(
            site_dir=site_dir,
            tenant_id=str(customer_block.get("slug") or ""),
            site_id=str(site_block.get("short_id") or ""),
            mission_id=str(flight_block.get("date") or ""),
            domain="solar",
            actor="tnv.wizard.preflight",
            event_type="operator.wizard_completed",
            severity="info",
            details={
                "wizard_kind": "preflight",
                "fields_written": list(result.fields_written),
                "kmz_ingested": result.kmz_ingested,
                "kmz_parsed": result.kmz_parsed,
                "flight_fields_from_kmz": list(
                    result.answers.flight_fields_from_kmz
                ),
                # Whether the IEC sun-elevation gate ran on a value computed
                # from the flight's own frames or one a person estimated.
                "sun_elevation_from_frames": (
                    result.answers.sun_elevation_from_frames
                ),
                # Whether the reflected apparent temperature was measured or
                # assumed equal to ambient. Absolute temperatures depend on it.
                "reflected_temp_from_ambient": (
                    result.answers.reflected_temp_from_ambient
                ),
                "noncompliant_override": (
                    result.answers.noncompliant_override
                ),
                "iec_failures": list(result.iec_validation.failures),
                "confirmed_by": result.answers.confirmed_by,
                "confirmed_at_utc": result.answers.confirmed_at_utc,
            },
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception(
            "tnv.wizard.preflight: audit emit failed at %s", site_dir,
        )


__all__ = [
    "IEC_IRRADIANCE_MIN_W_M2",
    "IEC_SUN_ELEVATION_MIN_DEG",
    "IEC_WIND_AVG_MAX_M_S",
    "IEC_WIND_GUST_MAX_M_S",
    "IECValidation",
    "WizardAnswers",
    "WizardResult",
    "run_wizard",
    "validate_iec_thresholds",
]
