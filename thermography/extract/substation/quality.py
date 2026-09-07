"""
Quality-flag detection for substation extractions.

Two scopes:
  1. Frame-level — flagged by the modality-specific extractors. Sets flags on
     a single ``SubstationExtraction``.
  2. Survey-level — looked at after the whole mission is extracted. Out of
     scope for this scaffold.

cv-ml should treat any extraction with ``has_blocking_quality_issue() == True``
as not-for-detection. It may still be displayed in the review UI for operator
inspection (mirror of the methane / solar policy).

Standards basis for the conditions
----------------------------------
- NETA MTS-2019 Table 100.18, footnotes — severity-by-load reference. Below
  ``NETA_LOAD_REFERENCE_PERCENT`` of nameplate, ΔT-vs-similar-component is not
  a quantitative basis for severity; raise ``load_too_low`` and let the
  downstream classifier downgrade or refuse a tier.
- ISO 18434-1 §6.4 — convective cooling above ``ISO_18434_MAX_WIND_M_S``
  masks ΔT. Raise ``wind_too_high`` and block.
- ASTM E1934 §7.3 — solar reflection check is mandatory near solar noon on
  glossy hardware. ``ASTM_E1934_SOLAR_REFLECTION_CHECK_REQUIRED`` is a
  module-level constant that the thermal extractor (when written) is
  expected to consult before emitting calibrated °C in the suspect window.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

import logging

logger = logging.getLogger(__name__)



# ---------------------------------------------------------------------------
# Quality flag enumeration
# ---------------------------------------------------------------------------

# Possible quality flags. Keep ASCII-sortable for log greppability.
QUALITY_FLAGS: frozenset[str] = frozenset({
    # --- Loading context ---
    "load_too_low",                  # < NETA_LOAD_REFERENCE_PERCENT nameplate
    "load_unknown",                  # SCADA unavailable; load_percent is None
    "bay_id_missing",                # load_context.bay_id is empty

    # --- Environment ---
    "wind_too_high",                 # SUSTAINED wind > ISO_18434_MAX_WIND_M_S
    "wind_gusts_above_ceiling",      # gust over the ceiling; soft, annotates
    "wind_not_measured",
    # 🔴 "the check did not run" is a THIRD state, and it had been collapsed
    # into "the check passed". `check_saturation`, `check_motion_blur` and
    # `check_solar_reflection` are unimplemented stubs that raise
    # NotImplementedError, and `collect_frame_flags` caught it and passed.
    #
    # `saturated` is a BLOCKING flag. So on every real substation frame the
    # blocking saturation gate raised, was swallowed, and the run reported
    # `any_blocking_gate_fired: false` -- a false assurance written into a
    # durable artifact. A check that CANNOT fail reads exactly like one that
    # passed.
    #
    # Soft by design: an unavailable check is not evidence of a bad frame, and
    # blocking on it would stop every substation run until three stubs are
    # implemented. What it must not do is stay silent.
    "quality_checks_unavailable",             # absent reading -- NOT the same as calm
    "ambient_too_cold",              # < 0 °C — equipment may be sub-operating-temp
    "ambient_too_hot",               # > 40 °C — derate regime, severity changes
    "humidity_too_high",             # > 80% — corona detection unreliable

    # --- Optical / radiometric ---
    "solar_glint",                   # visual modality, specular sun in frame
    "solar_reflection_on_target",    # thermal modality, sun reflection -> false hotspot
    "solar_blind_window_violation",  # UV camera in direct sun w/o proper filter
    "motion_blur",
    "saturated",
    "partial_component_in_frame",

    # --- Calibration ---
    "nuc_stale",                     # thermal NUC > 5 min ago
    "target_emissivity_unreliable",  # surface in UNRELIABLE_MATERIALS
    "target_emissivity_unknown",     # surface not in emissivity table

    # --- Pose / nav ---
    "rtk_lost",
    "gps_dropout",
    "imu_glitch",

    # --- Compliance ---
    "nerc_cip_unclassified",         # provenance.nerc_cip_classification == "unknown"
})

# Flags that hard-block the extraction from being fed to cv-ml. Soft flags
# (e.g. ``ambient_too_hot``) propagate but do not block — downstream
# severity classification may de-rate or annotate instead.
BLOCKING_FLAGS: frozenset[str] = frozenset({
    "wind_too_high",
    # ⛔ `nuc_stale` WAS HERE AND IS DELIBERATELY NOT ANY MORE (2026-09-06,
    # owner decision before the first real substation flight).
    #
    # Its age is computed from ONE mission-wide `nuc_last_done_utc` in
    # site.toml, so it grows monotonically across the flight: everything past
    # minute 5 of a 20-40 minute survey blocked, i.e. 75-88% of frames, or
    # 100% if the operator recorded the pre-flight NUC time -- which is what
    # the field name invites.
    #
    # The THRESHOLD was never the problem; the MODEL was. An uncooled
    # microbolometer shutter-NUCs autonomously many times per flight and DJI
    # does not expose per-frame NUC state, so a mission constant cannot
    # describe it. Blocking on a quantity we cannot actually observe discarded
    # good data and told the operator nothing true.
    #
    # ⚠️ It still FIRES as a soft flag: it reaches the finding and the run
    # summary, and a run whose NUC record is genuinely stale stays visible.
    # Re-blocking it requires a per-frame NUC signal, not a smaller number.
    "saturated",
    "rtk_lost",
    "target_emissivity_unreliable",   # cannot trust °C — block; reshoot
    "solar_blind_window_violation",   # UV detector unusable
})


# ---------------------------------------------------------------------------
# Standards-derived numeric thresholds
# ---------------------------------------------------------------------------

NETA_LOAD_REFERENCE_PERCENT: float = 30.0
"""NETA MTS-2019 Table 100.18 footnote: minimum % of nameplate load below
which a ΔT-vs-similar-component reading is not a quantitative severity
basis. Below this, raise ``load_too_low``."""

ISO_18434_MAX_WIND_M_S: float = 5.0
"""ISO 18434-1 §6.4: maximum sustained wind for quantitative thermography.
Above this, convective cooling masks the temperature signature. Blocking."""

ASTM_E1934_SOLAR_REFLECTION_CHECK_REQUIRED: bool = True
"""ASTM E1934 §7.3: code that surveys near solar noon on glossy hardware
MUST run a specular-highlight check before emitting calibrated °C. The
thermal extractor consults this constant; if a check is skipped, the
extractor records the omission in ``extractor_params`` for audit."""


# Soft thresholds (move to YAML once the first real dataset lands).
NUC_STALE_SECONDS: float = 300.0          # 5 minutes
AMBIENT_TOO_COLD_C: float = 0.0
AMBIENT_TOO_HOT_C: float = 40.0
HUMIDITY_TOO_HIGH_PCT: float = 80.0
SATURATION_FRAC_THRESHOLD: float = 0.001  # > 0.1% saturated pixels
MOTION_BLUR_LAPLACIAN_THRESHOLD: float = 100.0
SOLAR_ELEVATION_CHECK_DEG: float = 30.0   # above this, run solar-reflection check


# ---------------------------------------------------------------------------
# Frame-level checks
# ---------------------------------------------------------------------------


def check_load(load_context: Any) -> list[str]:
    """Return load-context flags.

    - ``load_too_low``  if ``load_percent`` known AND < NETA_LOAD_REFERENCE_PERCENT.
    - ``load_unknown``  if ``load_percent`` is None.
    - ``bay_id_missing`` if ``bay_id`` is empty / falsy.
    """
    flags: list[str] = []
    lp = getattr(load_context, "load_percent", None)
    if lp is None:
        flags.append("load_unknown")
    elif lp < NETA_LOAD_REFERENCE_PERCENT:
        flags.append("load_too_low")
    if not getattr(load_context, "bay_id", None):
        flags.append("bay_id_missing")
    return flags


def check_wind(ambient: Any) -> "list[str]":
    """Wind flags: the ISO ceiling on SUSTAINED wind, gusts annotated.

    🔴 THE CEILING APPLIES TO SUSTAINED WIND, NOT TO GUSTS. ISO 18434-1's
    5 m/s is a sustained-wind criterion; a gust is a transient that the
    surface's thermal mass rides out. This function used to compare BOTH
    against it and return the same BLOCKING flag either way.

    ⛔ Measured against the shipped gates before this change: a 3.0 m/s mean
    with a 6.0 m/s gust -- a calm day -- raised `wind_too_high`, which is in
    :data:`BLOCKING_FLAGS`, so detect() was skipped and the run produced ZERO
    detections. Four of five realistic Ohio-winter scenarios zeroed out this
    way. An Ohio winter day rarely has gusts under 5 m/s, so the flight would
    have been wasted on arrival.

    ⚠️ The gust is NOT discarded. It raises `wind_gusts_above_ceiling`, which
    is a soft flag: it propagates onto the finding and into the run summary so
    a reviewer can see the conditions, and severity may be de-rated
    downstream. Dropping the reading entirely would be the failure path
    producing the value that means "fine".

    ⛔ Neither reading is defaulted. An ABSENT wind measurement raises
    `wind_not_measured` rather than passing: IEC and ISO both require wind to
    be measured, and solar shipped a report printing "0 m/s - PASS" for
    exactly this (#612). Zero is a calm day; absent is an unmeasured one.
    """
    flags: "list[str]" = []
    avg = getattr(ambient, "wind_avg_m_per_s", None)
    gust = getattr(ambient, "wind_gust_m_per_s", None)

    if avg is None:
        flags.append("wind_not_measured")
    elif avg > ISO_18434_MAX_WIND_M_S:
        flags.append("wind_too_high")

    if gust is not None and gust > ISO_18434_MAX_WIND_M_S:
        flags.append("wind_gusts_above_ceiling")
    return flags


def check_ambient_temp(ambient: Any) -> list[str]:
    """Return cold / hot ambient flags."""
    flags: list[str] = []
    t = getattr(ambient, "air_temp_c", None)
    if t is None:
        return flags
    if t < AMBIENT_TOO_COLD_C:
        flags.append("ambient_too_cold")
    if t > AMBIENT_TOO_HOT_C:
        flags.append("ambient_too_hot")
    return flags


def check_humidity(ambient: Any) -> Optional[str]:
    """Return 'humidity_too_high' if RH > 80% (corona detection unreliable)."""
    rh = getattr(ambient, "rh_percent", None)
    if rh is None:
        return None
    if rh > HUMIDITY_TOO_HIGH_PCT:
        return "humidity_too_high"
    return None


def check_rtk(pose: Any) -> Optional[str]:
    """Return 'rtk_lost' if pose.rtk_fix is False."""
    return None if getattr(pose, "rtk_fix", False) else "rtk_lost"


def check_nuc_age(nuc_age_seconds_at_capture: float) -> Optional[str]:
    """Return 'nuc_stale' if NUC older than threshold."""
    if nuc_age_seconds_at_capture > NUC_STALE_SECONDS:
        return "nuc_stale"
    return None


def check_saturation(frame: Any, dn_max: int = 16383) -> Optional[str]:
    """Flag frame as saturated if > SATURATION_FRAC_THRESHOLD of pixels max out.

    Pass the raw DN array (pre-radiometric-inversion).
    """
    # TODO: implement
    #   import numpy as np
    #   sat_frac = float((frame >= dn_max).mean())
    #   if sat_frac > SATURATION_FRAC_THRESHOLD: return "saturated"
    #   return None
    raise NotImplementedError


def check_motion_blur(frame: Any) -> Optional[str]:
    """Variance-of-Laplacian motion-blur estimator on the 8-bit-normalised frame."""
    # TODO: implement via cv2.Laplacian on a normalised view of `frame`.
    raise NotImplementedError


def check_solar_reflection(
    thermal_array: Any,
    *,
    solar_elevation_deg: Optional[float],
    solar_irradiance_w_per_m2: Optional[float],
) -> Optional[str]:
    """ASTM E1934 §7.3 solar-reflection check on a thermal frame.

    Returns 'solar_reflection_on_target' if a specular-highlight signature is
    detected in the thermal array while solar elevation is high. The
    detector is a small-blob extremum filter — very small (< ~5 px),
    very bright spots with sharp falloff are characteristic of mirrored
    sun on polished hardware rather than a genuine joule-heated hotspot.

    Implementation note: only runs when
    ``solar_elevation_deg > SOLAR_ELEVATION_CHECK_DEG`` AND
    ``ASTM_E1934_SOLAR_REFLECTION_CHECK_REQUIRED is True``.
    """
    if not ASTM_E1934_SOLAR_REFLECTION_CHECK_REQUIRED:
        return None
    if solar_elevation_deg is None or solar_elevation_deg < SOLAR_ELEVATION_CHECK_DEG:
        return None
    # TODO: implement small-blob extremum detection
    #   - top-hat morphology on a normalised view
    #   - threshold by (peak - local_median) / local_mad
    #   - if any blob exceeds threshold AND area < ~5 px, return the flag
    raise NotImplementedError


def check_uv_solar_blind(
    *,
    solar_blind_window_nm: tuple[float, float],
    solar_irradiance_w_per_m2: Optional[float],
    solar_elevation_deg: Optional[float],
) -> Optional[str]:
    """Return 'solar_blind_window_violation' if UV inspection conditions
    place the sensor outside its solar-blind operating regime.

    Solar-blind UV cameras (Ofil, CoroCAM) rely on the 240-280 nm window
    being free of solar contribution because the ozone layer absorbs UV-C
    near the ground. The window is only "blind" when:
      - the filter is genuinely 240-280 nm (not a wider polymer window), AND
      - direct sunlight is not so bright that the small filter leak rate
        overwhelms the corona signal.

    Returns the flag when either condition is violated.
    """
    low, high = solar_blind_window_nm
    if low > 280.0 or high < 240.0:
        # Window does not cover the solar-blind region — wrong filter.
        return "solar_blind_window_violation"
    # TODO: implement direct-sun-overload check
    #   if solar_irradiance_w_per_m2 is not None and solar_elevation_deg is not None
    #   and irradiance > <vendor threshold> and elevation > <vendor angle>:
    #       return "solar_blind_window_violation"
    return None


def check_nerc_cip(provenance: dict) -> Optional[str]:
    """Return 'nerc_cip_unclassified' if classification is 'unknown'."""
    cip = provenance.get("nerc_cip_classification", "unknown")
    if cip == "unknown":
        return "nerc_cip_unclassified"
    return None


def check_emissivity_assumption(
    *,
    assumed_emissivity: Optional[float],
    threshold: float = 0.40,
) -> Optional[str]:
    """Return 'target_emissivity_unreliable' if the operator-set uniform
    emissivity at extraction time is below the unreliability threshold.

    Note: this is only the EXTRACTION-TIME check. cv-ml will run a finer
    per-component check downstream once it has segmented the frame and can
    look up each component's true ε in ``emissivity.SUBSTATION_EMISSIVITY``.
    """
    if assumed_emissivity is None:
        return "target_emissivity_unknown"
    if assumed_emissivity < threshold:
        return "target_emissivity_unreliable"
    return None


# ---------------------------------------------------------------------------
# Aggregator
# ---------------------------------------------------------------------------


def collect_frame_flags(
    *,
    pose: Any,
    ambient: Any,
    load_context: Any,
    provenance: dict,
    modality: str,
    nuc_age_seconds_at_capture: Optional[float] = None,
    raw_frame: Any = None,
    assumed_emissivity: Optional[float] = None,
    solar_elevation_deg: Optional[float] = None,
    solar_blind_window_nm: Optional[tuple[float, float]] = None,
) -> list[str]:
    """Run all applicable frame-level checks and return a deduplicated,
    sorted list of flags.

    Individual checks that raise NotImplementedError (vendor SDK not
    bound, OpenCV not installed, etc.) are skipped silently — this
    function is meant to be called from inside an extractor that already
    knows what data it has and which checks are wired.

    Mirrors the M4 audit lesson from solar: any unusual condition gets a
    log warning AND a quality flag. The logger.warning is the caller's
    responsibility — this aggregator just returns the flags.
    """
    flags: list[str] = []
    # Which checks could not run on this frame. Kept separate from
    # `flags` so the two are never confused: a flag says something about
    # the FRAME, this says something about our ABILITY TO JUDGE it.
    unavailable: list[str] = []

    # Pose
    rtk = check_rtk(pose)
    if rtk:
        flags.append(rtk)

    # Environment
    # check_wind returns a LIST now: the sustained-wind ceiling is blocking,
    # the gust annotation and the not-measured flag are soft.
    flags.extend(check_wind(ambient))
    flags.extend(check_ambient_temp(ambient))
    humid = check_humidity(ambient)
    if humid:
        flags.append(humid)

    # Load context
    flags.extend(check_load(load_context))

    # NERC CIP
    cip = check_nerc_cip(provenance)
    if cip:
        flags.append(cip)

    # Modality-specific
    if modality == "thermal_radiometric":
        if nuc_age_seconds_at_capture is not None:
            nuc = check_nuc_age(nuc_age_seconds_at_capture)
            if nuc:
                flags.append(nuc)
        em = check_emissivity_assumption(assumed_emissivity=assumed_emissivity)
        if em:
            flags.append(em)
        if raw_frame is not None:
            try:
                sat = check_saturation(raw_frame)
                if sat:
                    flags.append(sat)
            except NotImplementedError:
                unavailable.append("saturation")
            try:
                mb = check_motion_blur(raw_frame)
                if mb:
                    flags.append(mb)
            except NotImplementedError:
                unavailable.append("motion_blur")
            try:
                sr = check_solar_reflection(
                    raw_frame,
                    solar_elevation_deg=solar_elevation_deg,
                    solar_irradiance_w_per_m2=getattr(
                        ambient, "solar_irradiance_w_per_m2", None
                    ),
                )
                if sr:
                    flags.append(sr)
            except NotImplementedError:
                unavailable.append("solar_reflection")

    elif modality == "uv_corona":
        if solar_blind_window_nm is not None:
            try:
                uv_violation = check_uv_solar_blind(
                    solar_blind_window_nm=solar_blind_window_nm,
                    solar_irradiance_w_per_m2=getattr(
                        ambient, "solar_irradiance_w_per_m2", None
                    ),
                    solar_elevation_deg=solar_elevation_deg,
                )
                if uv_violation:
                    flags.append(uv_violation)
            except NotImplementedError:
                unavailable.append("uv_solar_blind")

    elif modality == "visual_rgb":
        if raw_frame is not None:
            try:
                mb = check_motion_blur(raw_frame)
                if mb:
                    flags.append(mb)
            except NotImplementedError:
                unavailable.append("motion_blur")
            try:
                sat = check_saturation(raw_frame, dn_max=255)
                if sat:
                    flags.append(sat)
            except NotImplementedError:
                unavailable.append("saturation")

    if unavailable:
        # One flag, not one per check: the operator-facing fact is "some
        # quality checks did not run", and the detail belongs in the log
        # rather than multiplying the flag vocabulary.
        logger.warning(
            "substation quality checks unavailable on this frame: %s "
            "(unimplemented stubs) — `saturated` is a BLOCKING flag, so its "
            "absence is NOT evidence the frame is clean",
            ", ".join(sorted(set(unavailable))),
        )
        flags.append("quality_checks_unavailable")

    return sorted(set(flags))


__all__ = [
    "QUALITY_FLAGS",
    "BLOCKING_FLAGS",
    "NETA_LOAD_REFERENCE_PERCENT",
    "ISO_18434_MAX_WIND_M_S",
    "ASTM_E1934_SOLAR_REFLECTION_CHECK_REQUIRED",
    "NUC_STALE_SECONDS",
    "AMBIENT_TOO_COLD_C",
    "AMBIENT_TOO_HOT_C",
    "HUMIDITY_TOO_HIGH_PCT",
    "check_load",
    "check_wind",
    "check_ambient_temp",
    "check_humidity",
    "check_rtk",
    "check_nuc_age",
    "check_saturation",
    "check_motion_blur",
    "check_solar_reflection",
    "check_uv_solar_blind",
    "check_nerc_cip",
    "check_emissivity_assumption",
    "collect_frame_flags",
]
