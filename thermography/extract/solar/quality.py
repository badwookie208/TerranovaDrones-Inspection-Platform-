"""
Quality-flag detection for solar PV thermal extractions.

Two scopes:
  1. Environment-level — applied to the whole extraction from the ambient +
     calibration record. The IEC validity gates (irradiance, wind, GSD,
     emissivity) live here. ``collect_environment_flags`` is the entrypoint.
  2. Frame-level — for the per-frame R-JPEG path: motion blur, saturation,
     partial-module-in-frame, NUC age. These are stubbed for the methane-style
     opencv-based checks; the SHAPE is set but the bodies remain TODO.

cv-ml should treat any extraction with ``has_blocking_quality_issue() ==
True`` as not-for-detection. It may still be displayed in the review UI so
the operator can see why a frame / tile was excluded.

Standards basis
---------------
- IEC 62446-1 §10.2 — irradiance >= 600 W/m^2, wind <= 4 m/s, no recent
  weather transitions during inspection.
- IEC TS 62446-3 §6.4 — GSD <= 5 cm/px for cell-level work.
- IEC TS 62446-3 Annex A — emissivity 0.85 default for AR-coated PV glass.
- IEA PVPS T13-10 §4.3 — emissivity guidance, NUC handling.

Flag-set design note
--------------------
False positives at this gate are cheap (operator re-flies a leg, or excludes
a known-uniform sub-area from quantitative scoring). A missed bad-data
detection that propagates downstream is expensive — it shows up in a
utility-engineer review as a hotspot called on data that does not support
the call. The flag set is therefore deliberately conservative.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional, TYPE_CHECKING

from .contract import (
    IEC_MAX_WIND_M_S,
    IEC_MIN_IRRADIANCE_W_PER_M2,
    IEC_TS_62446_3_MAX_GSD_M_PER_PX,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .contract import SolarAmbient, SolarCalibration


# ---------------------------------------------------------------------------
# Possible quality flags
# ---------------------------------------------------------------------------
# Keep this set ASCII-sortable for log greppability and stable between
# revisions; adding a flag here is a non-breaking change but renaming or
# removing one breaks the review UI badges and the audit log queries.

QUALITY_FLAGS: frozenset[str] = frozenset({
    # --- Environmental / IEC validity gates ---------------------------------
    "irradiance_too_low",          # IEC 62446-1: < 600 W/m^2
    "irradiance_unknown",          # operator did not record irradiance
    "wind_too_high",               # IEC 62446-1: > 4 m/s sustained
    "ambient_too_cold",            # < 5 °C — measurement reliability drops
    "ambient_too_hot",             # > 45 °C — string current at full, dynamic range tight
    "cloud_shadow_transit",        # weather transition during inspection
    # --- Geometric / acquisition ------------------------------------------
    "gsd_too_coarse",              # IEC TS 62446-3: > 5 cm/px
    "gsd_unknown",
    "partial_module_in_frame",     # rjpeg only — module edge clipped
    "panel_grid_unresolved",       # reserved for cv-ml feedback; not raised by extractor
    "dem_lookup_skipped",          # off-nadir / hilly-terrain capture where the
                                   # DEM lookup would refine AGL beyond the EXIF
                                   # RelativeAltitude tag. Informational; downstream
                                   # GSD + boresight ray may have additional error.
                                   # Standard nadir PV inspections at fixed AGL don't
                                   # raise this — RelativeAltitude IS AGL there.
    # --- Calibration ------------------------------------------------------
    "emissivity_out_of_range",     # < 0.80 or > 0.95
    "reflected_temp_missing",      # Trefl absent or factory-default 25 °C
    "scene_temps_implausible",     # the EXTRACTED scene cannot be right: its
                                   # distribution sits impossibly far from ambient.
                                   # Almost always a bad reflected-temperature
                                   # input, which shifts every absolute °C without
                                   # changing anything a per-input check inspects.
    "nuc_stale",                   # microbolometer NUC > 5 min ago
    "camera_model_mismatch",       # EXIF camera != mission calibration.camera_model
                                   # (soft flag — cv-ml may still process; audit only)
    # --- Sensor health / image domain --------------------------------------
    "motion_blur",
    "saturated",
    # --- Pose / nav -------------------------------------------------------
    "rtk_lost",
    "rtk_absent_acknowledged",     # site declares [rtk_gate] in site.toml — the
                                   # aircraft has NO RTK module and ~1-3 m GPS is
                                   # knowingly accepted. SOFT by design: it records
                                   # an operator decision, and is a different fact
                                   # from `rtk_lost`, which means an RTK-equipped
                                   # flight silently LOST its fix mid-mission.
                                   # Downgraded, never dropped — the deliverable
                                   # must still say the coordinates are GPS-grade.
    "gps_dropout",
    "imu_glitch",
    # --- Ortho path-specific ----------------------------------------------
    "radiometric_validation_failed",  # mirrors tnv.validate ValidationResult.passed=False
})


# Flags that hard-block the extraction from being fed to cv-ml.
# Soft flags (e.g., partial_module_in_frame) propagate as metadata but do not
# stop detection — the operator may still want to see the detector output for
# context, even if it cannot be billed against the IEC report.
BLOCKING_FLAGS: frozenset[str] = frozenset({
    # An impossible scene must never reach a customer: every absolute °C in the
    # run is shifted, so severity, the punch list and the $ figures are all built
    # on numbers that cannot be true.
    "scene_temps_implausible",
    "irradiance_too_low",
    "wind_too_high",
    "gsd_too_coarse",
    "radiometric_validation_failed",
    "saturated",
    "nuc_stale",
    "rtk_lost",
})


# ---------------------------------------------------------------------------
# Thresholds (re-exported from contract for convenience)
# ---------------------------------------------------------------------------
# These mirror the canonical constants in contract.py. The duplication is
# intentional — quality.py is the one module the review UI and audit logger
# pull from for "why was this flagged", and having the threshold next to the
# flag definition is what an auditor expects to see when they grep.

AMBIENT_T_MIN_C: float = 5.0
AMBIENT_T_MAX_C: float = 45.0

EMISSIVITY_MIN: float = 0.80
EMISSIVITY_MAX: float = 0.95

NUC_STALE_SECONDS: float = 300.0  # 5 minutes — DJI uncooled microbolometer

# IEC default Trefl ("operator forgot to set it") sentinel.
REFLECTED_TEMP_FACTORY_DEFAULT_C: float = 25.0
REFLECTED_TEMP_DEFAULT_TOLERANCE_C: float = 0.5


# ---------------------------------------------------------------------------
# Environment-level checks
# ---------------------------------------------------------------------------


def collect_environment_flags(
    ambient: "SolarAmbient",
    calibration: "SolarCalibration",
    gsd_m_per_px: Optional[float],
) -> list[str]:
    """
    Apply every IEC environment-level check and return the matching flag
    strings, deduplicated and sorted.

    Parameters
    ----------
    ambient : SolarAmbient
        Environmental record at capture time. ``None`` for a sub-field
        (e.g. ``irradiance_w_per_m2 is None``) is the trigger for the
        corresponding ``*_unknown`` flag.
    calibration : SolarCalibration
        Camera + radiometric calibration record at capture time. Used for
        emissivity range, Trefl sentinel-default detection, and NUC age.
    gsd_m_per_px : float | None
        Ground sample distance at capture. ``None`` -> ``gsd_unknown``.
        Greater than ``IEC_TS_62446_3_MAX_GSD_M_PER_PX`` -> ``gsd_too_coarse``.

    Returns
    -------
    list[str]
        Subset of ``QUALITY_FLAGS``. Sorted for log stability.
    """
    flags: list[str] = []

    # --- Irradiance (IEC 62446-1 §10.2)
    if ambient.irradiance_w_per_m2 is None:
        flags.append("irradiance_unknown")
    elif ambient.irradiance_w_per_m2 < IEC_MIN_IRRADIANCE_W_PER_M2:
        flags.append("irradiance_too_low")

    # --- Wind (IEC 62446-1 §10.2). Sustained mean is the gate; gusts are
    # advisory but not blocking on their own.
    if (
        ambient.wind_avg_m_per_s is not None
        and ambient.wind_avg_m_per_s > IEC_MAX_WIND_M_S
    ):
        flags.append("wind_too_high")

    # --- Ambient temperature reliability band
    if ambient.air_temp_c < AMBIENT_T_MIN_C:
        flags.append("ambient_too_cold")
    elif ambient.air_temp_c > AMBIENT_T_MAX_C:
        flags.append("ambient_too_hot")

    # --- GSD (IEC TS 62446-3 §6.4)
    if gsd_m_per_px is None:
        flags.append("gsd_unknown")
    elif gsd_m_per_px > IEC_TS_62446_3_MAX_GSD_M_PER_PX:
        flags.append("gsd_too_coarse")

    # --- Emissivity range
    if (
        calibration.emissivity < EMISSIVITY_MIN
        or calibration.emissivity > EMISSIVITY_MAX
    ):
        flags.append("emissivity_out_of_range")

    # --- Reflected apparent temperature: factory default sentinel
    if abs(
        calibration.reflected_apparent_temp_c
        - REFLECTED_TEMP_FACTORY_DEFAULT_C
    ) < REFLECTED_TEMP_DEFAULT_TOLERANCE_C:
        # 25.0 °C exactly is almost certainly the operator forgetting to
        # change the factory default — see tnv.ingest audit messaging.
        flags.append("reflected_temp_missing")

    return sorted(set(flags))


# ---------------------------------------------------------------------------
# Frame-level checks (R-JPEG path)
# ---------------------------------------------------------------------------


#: How far the scene's COLD END may sit ABOVE ambient before the radiometry is
#: not believable. Some part of a PV scene — shaded ground, a sky-facing edge —
#: reads at or below air temperature; a 1st percentile far above ambient means the
#: whole scale has been pushed up.
#:
#: Measured on block 85, processed with reflected_temp_c = 0.0 (the value that
#: ships when nobody measures, and the one the factory-default check misses):
#:     Trefl 0  -> scene p01 50.9 °C, p50 68.2, p99 81.3   ← impossible
#:     Trefl 35 -> scene p01 35.7 °C, p50 53.9, p99 70.2
#:     Trefl 45 -> scene p01 28.1 °C, p50 48.0, p99 65.1   ← plausible West Texas
#: Ambient there was ~35-40 °C, so the bad run sat ~+15 K above ambient at p01
#: while a good one sat at or below it. 10 K leaves room for a genuinely warm
#: scene without admitting that failure.
SCENE_P01_MAX_ABOVE_AMBIENT_K: float = 10.0

#: How far the scene's MEDIAN may sit BELOW ambient. Under inspection irradiance
#: (>= 600 W/m² by the IEC gate) panels run well ABOVE air temperature — NOCT puts
#: them at 55-65 °C for ~1000 W/m² — so a median below ambient means the scale has
#: been pushed down.
#:
#: Measured on block 072, where the operator's reflected-temperature reading of
#: 77 °C was tested and rejected:
#:     Trefl 77   -> scene p50 6.2 °C, p01 -17.9   ← impossible at midday
#:     Trefl 33.9 -> scene p50 56.1 °C, p99 69.2   ← matches the NOCT expectation
#: Ambient was 33.9 °C, so the bad reading put the median 27.7 K BELOW ambient.
#: 10 K again: a cold-morning flight can legitimately run a few K under.
SCENE_P50_MAX_BELOW_AMBIENT_K: float = 10.0


#: ⭐ HOW MUCH AN ABSOLUTE TEMPERATURE FROM THIS EXTRACTOR IS WORTH, IN KELVIN.
#:
#: Not a tolerance anyone chose — a MEASURED property of the camera, and the
#: reason absolute temperatures cannot be quoted precisely no matter how good
#: the reflected-temperature input is.
#:
#: Measured 2026-08-11, block 087, on the cleanest possible experiment: the
#: drone HOVERING (FlightX/Y/ZSpeed all 0.0) with the gimbal fixed at -24.5°,
#: looking at a scene that could not itself change, for 2 minutes:
#:
#:     18:50:13   46.57 °C   ⎫
#:     18:50:15   46.17      ⎬ drift DOWN at ~0.2 K/s
#:     18:50:19   45.36      ⎪
#:     18:50:21   44.95      ⎭
#:     18:50:23   50.35      ← +5.40 K STEP
#:
#: Full-frame range across the hover: 44.95 - 50.37 °C, a **5.4 K sawtooth**.
#:
#: 🔑 THE DISCRIMINATING DETAIL: the whole distribution translates RIGIDLY at
#: each step — at 18:50:23 p05 moved +5.43, p50 +5.40, p95 +5.07. A change in
#: what the camera is POINTED AT alters the histogram's SHAPE; only a change in
#: the camera's own reference translates it whole. That is an uncooled
#: microbolometer re-referencing its shutter (NUC/FFC), which is why
#: `check_nuc_age` exists in this module.
#:
#: 🔴 WIDENED 2026-08-12 FROM ±3 K, ON A BETTER CONTROL THAT MEASURED WORSE.
#:
#: The note below used to end "widen this if a second aircraft measures worse".
#: It did not take a second aircraft — the SAME airframe, imaged properly, is
#: more than twice as bad. The 2026-08-11 hover above was 81 frames at 65.5°
#: off-nadir at 5 m AGL. On 2026-08-12, 166 frames over 119 s at **1.6°
#: off-nadir, 20 m AGL, max speed 0.10 m/s** — a far cleaner static scene:
#:
#:     frame median 54.70 - 67.45 °C   →   PEAK-TO-PEAK 12.74 K
#:     two NUC events, both single-frame drops: -12.73 K and -8.75 K
#:     period ~62 s, ramping +0.200 K/s between them
#:
#: The rigid-translation signature holds: the p05-p95 spread stays 19.77-21.89 K
#: (varying 2.12 K) while the median swings 12.74 K. Same artifact, larger.
#:
#: ⭐⭐ AND A CLOUD IS RULED OUT BY THE PANEL-vs-GROUND GAP. The operator reported
#: cloud during this flight and waited for irradiance to recover before the
#: measuring hover, so a static scene had to be DEMONSTRATED, not assumed. Panel
#: laminate and bare desert soil have very different thermal mass, so shading
#: cools them at different rates and the gap between them opens. At each step it
#: does not move:
#:
#:     frame  68:  panel -12.85 K, ground -12.77 K   → gap moved 0.08 K
#:     frame 155:  panel  -8.32 K, ground  -8.13 K   → gap moved 0.18 K
#:
#: Same amount, in ONE frame (~0.7 s) — orders of magnitude faster than a module
#: can cool. ⚠️ The cloud IS present in the data, as the slow component: the
#: panel-ground gap drifts 3.7-4.1 K across each hover. That is why the number
#: below is justified by the STEP MAGNITUDE (unambiguously instrumental) rather
#: than by raw peak-to-peak, which real reheating could inflate.
#:
#: ⭐⭐ AND IT IS NOT THE WEATHER, WHICH A CONTACT PROBE PROVED. A Fluke 1587FC
#: sat on one of the imaged modules throughout. Across the -12.73 K single-frame
#: step at 16:58:55 the probe moved **0.56 K**; over the whole window the camera
#: swung 12.74 K and the probe 2.56 K. A breeze cools the MODULE, and the probe
#: is ON the module — a real excursion appears in both. It appeared in one.
#:
#: ⇒ ±6.5 K covers half the largest INSTRUMENTAL step (12.73 / 2 = 6.37 K) with
#: the same small margin ±3 K gave the 5.4 K sawtooth. Consequences, easy to get
#: backwards:
#:   * an absolute °C from this extractor is worth ±6.5 K, NOT the 0.1 K its
#:     float precision implies;
#:   * NO reflected-temperature value fixes this — it is not a radiometric-input
#:     error, and tuning Trefl against it would be fitting an instrument artifact;
#:   * ΔT IS UNAFFECTED. A rigid offset cancels exactly in a within-frame
#:     difference, which is precisely why detection, severity and the IEC calls
#:     have been sound throughout on this same extractor.
#:
#: ⚠️ THE AMPLITUDE IS NOT A CONSTANT — 5.4 K then 12.74 K on one airframe. This
#: is a floor under the uncertainty, not a characterisation of it. Treat a future
#: SMALLER measurement as a quieter sample, never as grounds to narrow this;
#: narrowing needs many static-scene controls, not one good one.
#:
#: ⚠️ The NUC attribution remains the best explanation of a rigid sawtooth, not a
#: confirmed one — confirming it means finding a shutter-event timestamp in the
#: R-JPEG metadata.
ABSOLUTE_TEMPERATURE_UNCERTAINTY_K: float = 6.5


def check_scene_plausibility(
    temp_array: Any,
    ambient_air_temp_c: Optional[float],
) -> Optional[str]:
    """Is the EXTRACTED scene physically possible against this flight's ambient?

    🔴 Why this exists, and why it tests the OUTPUT rather than the input. The
    reflected-apparent-temperature input shifts every absolute °C in the run, and
    the existing check only catches the factory default (25 °C ± 0.5). Both real
    failures this platform has had slipped it:

    * **0.0 °C** — 25 K away from the default, so it passed cleanly; block 85's
      temperatures came out 15-23 K too hot and its p01 was 50.9 °C.
    * **77 °C** — a genuine instrument reading of the wrong thing; it would have
      put block 072's midday median at 6.2 °C.

    Both were caught by a human looking at the resulting distribution. Neither
    would be caught by any list of known-bad inputs, because neither value is
    special — what is wrong is the SCENE they produce. So this asks the question
    that actually distinguishes them.

    Returns ``"scene_temps_implausible"`` or ``None``. Returns ``None`` when
    ambient is unknown: without a reference this cannot judge, and inventing a
    verdict from an absolute band would re-introduce the site-specific constant
    this check exists to avoid. (An absent ambient is its own problem, flagged
    separately by the acquisition checks.)
    """
    if ambient_air_temp_c is None:
        return None
    stats = scene_temperature_stats(temp_array)
    if stats is None:
        return None

    if stats["p01"] - ambient_air_temp_c > SCENE_P01_MAX_ABOVE_AMBIENT_K:
        return "scene_temps_implausible"
    if ambient_air_temp_c - stats["p50"] > SCENE_P50_MAX_BELOW_AMBIENT_K:
        return "scene_temps_implausible"
    return None


def scene_temperature_stats(temp_array: Any) -> Optional[dict]:
    """The frame's ABSOLUTE temperature distribution, in °C.

    🔑 WHY THIS IS SPLIT OUT RATHER THAN LEFT INSIDE THE GATE. These percentiles
    were already computed on every frame and then discarded, and the run record
    kept only ``delta_t_c`` — so the platform retained no absolute temperature
    anywhere. That is a circular position for a codebase whose extractor is
    pinned at ``-candidate`` *because its absolute temperatures are unverified*:
    the evidence needed to settle the question was being thrown away, frame by
    frame, by the very check that computed it.

    Same array, same finite mask, same percentiles the gate uses — ONE
    implementation, so a retained p01 can never disagree with the p01 that
    decided the flag.

    Returns ``None`` for an absent, empty, or all-non-finite array: no
    distribution exists, and zeros would be a fabricated measurement.
    """
    if temp_array is None:
        return None

    import numpy as np

    arr = np.asarray(temp_array, dtype="float64")
    if arr.size == 0 or not np.isfinite(arr).any():
        return None
    finite = arr[np.isfinite(arr)]

    return {
        "p01": float(np.percentile(finite, 1)),
        "p50": float(np.percentile(finite, 50)),
        "p99": float(np.percentile(finite, 99)),
        "min": float(finite.min()),
        "max": float(finite.max()),
        "n_finite": int(finite.size),
    }


def check_nuc_age(
    nuc_last_done_utc: Optional[datetime],
    capture_utc: datetime,
) -> Optional[str]:
    """Return ``'nuc_stale'`` if NUC older than ``NUC_STALE_SECONDS``.

    ``None`` ``nuc_last_done_utc`` returns None — absence of NUC log is not
    the same as a stale NUC, and the operator may legitimately have NUC
    information only at the mission level rather than per-frame.
    """
    if nuc_last_done_utc is None:
        return None
    age = (capture_utc - nuc_last_done_utc).total_seconds()
    if age > NUC_STALE_SECONDS:
        return "nuc_stale"
    return None


def check_rtk(pose: Any) -> Optional[str]:
    """Return ``'rtk_lost'`` if ``pose.rtk_fix`` is False."""
    return None if getattr(pose, "rtk_fix", False) else "rtk_lost"


def check_saturation(frame: Any) -> Optional[str]:
    """
    Flag a thermal frame as saturated if a meaningful fraction of pixels sits
    at the sensor's upper temperature ceiling. For DJI microbolometers in
    "high gain" mode the ceiling is ~150 °C; pixels at the ceiling indicate
    the gain mode is wrong (operator should switch to "low gain"
    /150-550 °C range) and the array values are clipped.
    """
    # TODO: implement
    #   import numpy as np
    #   sat = float((frame >= SATURATION_C).mean())
    #   if sat > SATURATION_FRAC_THRESHOLD: return "saturated"
    raise NotImplementedError


def check_motion_blur(frame: Any) -> Optional[str]:
    """
    Variance-of-Laplacian motion-blur estimator on the normalised thermal
    frame. Below the threshold, flag as ``'motion_blur'``. Note: the
    thresholds calibrated for the OGI path do not transfer — PV thermal
    scenes have lower spatial-frequency content than oil-pad scenes.
    """
    # TODO: implement using cv2.Laplacian on a min-max normalised view.
    raise NotImplementedError


def check_partial_module(frame: Any, panel_mask: Any) -> Optional[str]:
    """
    Flag ``'partial_module_in_frame'`` when a module touches the frame edge.

    Per-frame anomaly localisation on a module that is clipped by the image
    border tends to alias the edge as a hotspot. The downstream ortho path
    does not have this problem (modules are stitched across frames), so this
    check is R-JPEG-only.
    """
    # TODO: implement once cv-ml ships the panel-mask generator. Until then
    # this remains a reserved flag, raised by cv-ml feedback if needed.
    raise NotImplementedError


__all__ = [
    "QUALITY_FLAGS",
    "BLOCKING_FLAGS",
    "AMBIENT_T_MIN_C",
    "AMBIENT_T_MAX_C",
    "EMISSIVITY_MIN",
    "EMISSIVITY_MAX",
    "NUC_STALE_SECONDS",
    "REFLECTED_TEMP_FACTORY_DEFAULT_C",
    "REFLECTED_TEMP_DEFAULT_TOLERANCE_C",
    "collect_environment_flags",
    "check_nuc_age",
    "check_rtk",
    "check_saturation",
    "check_motion_blur",
    "check_partial_module",
]
