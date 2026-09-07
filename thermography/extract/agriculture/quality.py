"""
Quality-flag detection for agriculture extractions.

Two scopes:
  1. Frame-level / tile-level — flagged by the modality-specific extractors.
     Sets flags on a single ``AgricultureExtraction``.
  2. Survey-level — looked at after the whole mission is extracted
     (e.g. ``solar_irradiance_unstable`` is a survey-level DLS variance check).
     Aggregator hooks exposed for the orchestrator to call once a mission's
     extractions are complete.

cv-ml should treat any extraction with ``has_blocking_quality_issue() == True``
as not-for-detection. It may still be displayed in the review UI for operator
inspection.

Standards / agronomy basis for the conditions
---------------------------------------------
- BRDF / solar-elevation threshold (30°) — multispectral reflectance panel
  references diverge non-linearly below this elevation; the panel-corrected
  reflectance can drift up to 15% from canopy zenith reflectance. Above this
  the BRDF tilt is recoverable.
- Wind ceiling (5 m/s) — above this, leaves roll and expose the duller
  abaxial surface; canopy NDVI drops 0.05-0.10 with no actual stress change.
- GSD ceilings — 2.5 cm/px is the practical lower bound for visual
  identification of individual corn plants pre-V6; 10 cm/px is the upper
  bound for block-level NDVI to remain agronomically informative.
- BBCH gating — below stage 12 (true-leaf emergence) soil dominates the
  canopy signal; above 89 (senescence) all indices saturate or invert.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable, Optional


# ---------------------------------------------------------------------------
# Quality flag enumeration
# ---------------------------------------------------------------------------

# Possible quality flags. Keep ASCII-sortable for log greppability.
QUALITY_FLAGS: frozenset[str] = frozenset({
    # --- Illumination / BRDF ---
    "solar_irradiance_unstable",      # DLS variance > 10% across the flight
    "solar_irradiance_unknown",       # No DLS / pyranometer reading recorded
    "solar_elevation_too_low",        # < SOLAR_ELEVATION_MIN_DEG

    # --- Panel-reference calibration ---
    "panel_reflectance_missing",      # No panel capture for the survey
    "panel_reflectance_stale",        # > PANEL_REFLECTANCE_STALE_SECONDS gap

    # --- Environment ---
    "wind_too_high",                  # > WIND_MAX_M_PER_S — leaves rolling
    "ambient_too_cold",               # < 5 °C — signal in dormant tissue is moot
    "rh_too_high",                    # > 80 % — dew on leaves

    # --- Resolution / coverage ---
    "gsd_too_coarse_for_plant_count", # > GSD_MAX_PLANT_COUNT_M_PER_PX
    "gsd_too_coarse_for_index_block", # > GSD_MAX_INDEX_BLOCK_M_PER_PX
    "gsd_unknown",

    # --- Agronomic context ---
    "growth_stage_unknown",
    "growth_stage_too_early",         # BBCH < 12 (pre-canopy)
    "growth_stage_too_late",          # BBCH > 89 (senescence)
    "crop_type_unknown",              # crop_type == "other"
    "field_context_incomplete",       # any required field_context key missing

    # --- Sensor / radiometric ---
    "nuc_stale",                      # multispectral non-uniformity drift
    "motion_blur",
    "saturated",                      # > 99.5% of dynamic range
    "wavelength_cal_stale",           # hyperspectral only

    # --- Camera identity ---
    "camera_model_mismatch",          # calibration.camera_model != EXIF model

    # --- Pose / nav ---
    "rtk_lost",
    # 🔴 An ORTHO TILE HAS NO FIX STATE. `rtk_lost` says "we had RTK and lost
    # it", which for a stitched product is simply false: georeferencing came
    # from the stitching solution, and its accuracy is a property of the
    # survey's GCP / RTK setup. Emitting `rtk_lost` there asserted something
    # no instrument reported.
    #
    # ⛔ This is BLOCKING, deliberately. Downgrading it would have been the
    # easy way to make the ortho path run, and it would be wrong: a
    # mis-georeferenced ortho puts a zone on the wrong part of the field and
    # sends a farmer to the wrong acre. The gate stays closed; only the
    # REASON changes, from a false one to a true one.
    #
    # An operator clears it by recording what they actually did — see
    # `[agriculture.calibration].survey_rtk_fix` — which is the same shape as
    # substation's `distance_to_target_m`: make the recorded fact reach the
    # extractor, and refuse honestly when it is absent.
    "ortho_positional_accuracy_not_recorded",
    "gps_dropout",
    "imu_glitch",

    # --- Compliance ---
    # NON-BLOCKING. Defaulting to farmer_confidential is the safe behaviour,
    # not a failure — it just prompts the compliance scrub to confirm with
    # the operator that the safe default is the correct classification for
    # this mission.
    "data_classification_default",
})

# Flags that hard-block the extraction from being fed to cv-ml. Soft flags
# (e.g. ``growth_stage_too_late``) propagate but do not block — downstream
# agronomic interpreters may de-rate or annotate instead.
BLOCKING_FLAGS: frozenset[str] = frozenset({
    "solar_irradiance_unstable",
    "panel_reflectance_missing",      # without panel, reflectance is meaningless
    "wind_too_high",
    "saturated",
    "nuc_stale",
    "wavelength_cal_stale",
    "rtk_lost",
    "ortho_positional_accuracy_not_recorded",
})


# ---------------------------------------------------------------------------
# Standards / agronomy-derived numeric thresholds
# ---------------------------------------------------------------------------

SOLAR_ELEVATION_MIN_DEG: float = 30.0
"""Below this solar elevation, the BRDF tilts the panel reference and
per-pixel reflectance retrievals drift non-linearly. Raise
``solar_elevation_too_low``."""

WIND_MAX_M_PER_S: float = 5.0
"""Above this mean / gust wind, leaves roll and expose the duller abaxial
surface; canopy index values shift without underlying physiology change.
Raise ``wind_too_high`` and block."""

GSD_MAX_PLANT_COUNT_M_PER_PX: float = 0.025
"""Maximum GSD that still resolves individual corn / soybean plants pre-V6
for stand-establishment counts. Above this, plant count is not defensible.
Raise ``gsd_too_coarse_for_plant_count``."""

GSD_MAX_INDEX_BLOCK_M_PER_PX: float = 0.10
"""Maximum GSD at which block-level NDVI / NDRE remains agronomically
informative (≈ 2-m blocks at typical row spacing). Raise
``gsd_too_coarse_for_index_block``."""

PANEL_REFLECTANCE_STALE_SECONDS: float = 300.0
"""5 minutes. Beyond this gap between the panel capture and the survey
midpoint, solar geometry / cloud cover has likely shifted enough to invalidate
the panel-reference reflectance retrieval. Raise ``panel_reflectance_stale``."""

DLS_VARIANCE_THRESHOLD_PERCENT: float = 10.0
"""Coefficient-of-variation threshold on the DLS per-band irradiance log
across the whole survey. Above this, clouds drifted through the flight and
adjacent flightlines are not on a common reflectance footing. Raise
``solar_irradiance_unstable`` and block."""

# --- Soft thresholds (move to YAML once first dataset lands) ---
AMBIENT_TOO_COLD_C: float = 5.0
RH_TOO_HIGH_PCT: float = 80.0
GROWTH_STAGE_TOO_EARLY_BBCH: int = 12
GROWTH_STAGE_TOO_LATE_BBCH: int = 89
NUC_STALE_SECONDS: float = 300.0
SATURATION_FRAC_THRESHOLD: float = 0.005     # 0.5% of pixels at top of DR
MOTION_BLUR_LAPLACIAN_THRESHOLD: float = 100.0
WAVELENGTH_RMSE_STALE_NM: float = 1.0


# ---------------------------------------------------------------------------
# Frame-level checks
# ---------------------------------------------------------------------------


def check_solar_elevation(ambient: Any) -> Optional[str]:
    """Return ``solar_elevation_too_low`` if elevation < threshold."""
    el = getattr(ambient, "solar_elevation_deg", None)
    if el is None:
        return None
    if el < SOLAR_ELEVATION_MIN_DEG:
        return "solar_elevation_too_low"
    return None


def check_solar_irradiance_known(ambient: Any) -> Optional[str]:
    """Return ``solar_irradiance_unknown`` if no irradiance was recorded."""
    irr = getattr(ambient, "solar_irradiance_w_per_m2", None)
    if irr is None:
        return "solar_irradiance_unknown"
    return None


def check_wind(ambient: Any) -> Optional[str]:
    """Return ``wind_too_high`` if mean OR gust exceeds the threshold."""
    avg = getattr(ambient, "wind_avg_m_per_s", None)
    gust = getattr(ambient, "wind_gust_m_per_s", None)
    if avg is not None and avg > WIND_MAX_M_PER_S:
        return "wind_too_high"
    if gust is not None and gust > WIND_MAX_M_PER_S:
        return "wind_too_high"
    return None


def check_ambient_temp(ambient: Any) -> Optional[str]:
    """Return ``ambient_too_cold`` if air temperature is below threshold."""
    t = getattr(ambient, "air_temp_c", None)
    if t is None:
        return None
    if t < AMBIENT_TOO_COLD_C:
        return "ambient_too_cold"
    return None


def check_humidity(ambient: Any) -> Optional[str]:
    """Return ``rh_too_high`` if RH > 80% (dew on leaves)."""
    rh = getattr(ambient, "rh_percent", None)
    if rh is None:
        return None
    if rh > RH_TOO_HIGH_PCT:
        return "rh_too_high"
    return None


def check_rtk(pose: Any) -> Optional[str]:
    """Return ``rtk_lost`` if pose.rtk_fix is False."""
    return None if getattr(pose, "rtk_fix", False) else "rtk_lost"


def check_gsd(gsd_m_per_px: Optional[float]) -> list[str]:
    """Return GSD-coarseness flags.

    Both flags can fire together (a 0.20 m/px ortho is coarse for both
    plant-count and block index).
    """
    flags: list[str] = []
    if gsd_m_per_px is None:
        flags.append("gsd_unknown")
        return flags
    if gsd_m_per_px > GSD_MAX_PLANT_COUNT_M_PER_PX:
        flags.append("gsd_too_coarse_for_plant_count")
    if gsd_m_per_px > GSD_MAX_INDEX_BLOCK_M_PER_PX:
        flags.append("gsd_too_coarse_for_index_block")
    return flags


def check_growth_stage(field_context: Any) -> list[str]:
    """Return growth-stage flags."""
    flags: list[str] = []
    bbch = getattr(field_context, "growth_stage_bbch", None)
    label = getattr(field_context, "growth_stage_label", None)
    if bbch is None and not label:
        flags.append("growth_stage_unknown")
        return flags
    if bbch is not None:
        if bbch < GROWTH_STAGE_TOO_EARLY_BBCH:
            flags.append("growth_stage_too_early")
        if bbch > GROWTH_STAGE_TOO_LATE_BBCH:
            flags.append("growth_stage_too_late")
    return flags


def check_crop_type(field_context: Any) -> Optional[str]:
    """Return ``crop_type_unknown`` if crop_type == 'other' (catch-all)."""
    crop = getattr(field_context, "crop_type", None)
    if crop == "other":
        return "crop_type_unknown"
    return None


def check_field_context_completeness(field_context: Any) -> Optional[str]:
    """Return ``field_context_incomplete`` if a non-optional field is missing.

    Currently the only strictly required field is ``crop_type``. The dataclass
    type-checks it at construction, but a defensive runtime check is cheap
    and survives Any-typed dict round-trips.
    """
    if not getattr(field_context, "crop_type", None):
        return "field_context_incomplete"
    return None


def check_panel_reflectance(
    *,
    panel_image_path: Optional[str],
    panel_capture_timestamp_utc: Optional[datetime],
    survey_midpoint_utc: Optional[datetime],
) -> list[str]:
    """Return panel-related flags.

    - ``panel_reflectance_missing`` if no panel capture path or values
      were recorded for the survey.
    - ``panel_reflectance_stale``   if the panel capture is older than
      ``PANEL_REFLECTANCE_STALE_SECONDS`` from the survey midpoint.
    """
    flags: list[str] = []
    if not panel_image_path:
        flags.append("panel_reflectance_missing")
        return flags
    if panel_capture_timestamp_utc is not None and survey_midpoint_utc is not None:
        gap = abs(
            (survey_midpoint_utc - panel_capture_timestamp_utc).total_seconds()
        )
        if gap > PANEL_REFLECTANCE_STALE_SECONDS:
            flags.append("panel_reflectance_stale")
    return flags


def check_wavelength_cal_stale(calibration: dict) -> Optional[str]:
    """Return ``wavelength_cal_stale`` if RMSE exceeds threshold.

    Only applicable to hyperspectral. The calibration dict carries
    ``wavelength_rmse_nm`` (residual from the last lab calibration).
    """
    rmse = calibration.get("wavelength_rmse_nm")
    if rmse is None:
        return None
    try:
        if float(rmse) > WAVELENGTH_RMSE_STALE_NM:
            return "wavelength_cal_stale"
    except (TypeError, ValueError):
        return None
    return None


def check_nuc_age(nuc_age_seconds_at_capture: Optional[float]) -> Optional[str]:
    """Return ``nuc_stale`` if NUC older than threshold (multispectral)."""
    if nuc_age_seconds_at_capture is None:
        return None
    if nuc_age_seconds_at_capture > NUC_STALE_SECONDS:
        return "nuc_stale"
    return None


def check_saturation(frame: Any, dn_max: int = 65535) -> Optional[str]:
    """Flag frame as saturated if > SATURATION_FRAC_THRESHOLD of pixels max out.

    Pass the raw DN array (pre-reflectance-retrieval).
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


def check_camera_model_match(
    *,
    calibration_camera_model: Optional[str],
    exif_camera_model: Optional[str],
) -> Optional[str]:
    """Return ``camera_model_mismatch`` if EXIF camera disagrees with cal.

    M4 audit lesson: any EXIF / metadata mismatch warrants a log warning
    (caller-side) AND a non-blocking quality flag. The classifier may still
    proceed but the operator gets a heads-up that the calibration record
    might be from a different airframe.
    """
    if not calibration_camera_model or not exif_camera_model:
        return None
    if str(calibration_camera_model).strip().lower() != str(exif_camera_model).strip().lower():
        return "camera_model_mismatch"
    return None


def check_data_classification_default(
    provenance: dict, *, default_applied: bool
) -> Optional[str]:
    """Return ``data_classification_default`` if the safe default was applied.

    Non-blocking — see module docstring + BLOCKING_FLAGS comment.

    The extractor knows whether it applied the default (caller did not pass
    a classification) and tells this checker via ``default_applied``. We do
    not re-derive the answer from the provenance dict because the dict will
    always carry a classification post ``__post_init__`` setdefault.
    """
    if default_applied:
        return "data_classification_default"
    return None


# ---------------------------------------------------------------------------
# Survey-level checks
# ---------------------------------------------------------------------------


def check_dls_irradiance_stability(
    per_band_irradiance_series: Optional[Iterable[Iterable[float]]],
) -> Optional[str]:
    """Return ``solar_irradiance_unstable`` if DLS variance exceeds threshold.

    ``per_band_irradiance_series`` is the survey-wide DLS log: an iterable of
    per-band irradiance vectors over time. We compute per-band coefficient
    of variation (std / mean) and flag if any band exceeds
    ``DLS_VARIANCE_THRESHOLD_PERCENT``. Survey-level — call from the
    orchestrator once the mission's extractions are aggregated.
    """
    # TODO: implement
    #   import numpy as np
    #   arr = np.asarray(list(per_band_irradiance_series), dtype=float)
    #   if arr.size == 0: return None
    #   cov = (arr.std(axis=0) / np.clip(arr.mean(axis=0), 1e-6, None)) * 100.0
    #   if float(cov.max()) > DLS_VARIANCE_THRESHOLD_PERCENT:
    #       return "solar_irradiance_unstable"
    #   return None
    raise NotImplementedError


# ---------------------------------------------------------------------------
# Aggregator
# ---------------------------------------------------------------------------


def collect_frame_flags(
    *,
    pose: Any,
    ambient: Any,
    field_context: Any,
    calibration: dict,
    provenance: dict,
    modality: str,
    gsd_m_per_px: Optional[float],
    nuc_age_seconds_at_capture: Optional[float] = None,
    raw_frame: Any = None,
    panel_image_path: Optional[str] = None,
    panel_capture_timestamp_utc: Optional[datetime] = None,
    survey_midpoint_utc: Optional[datetime] = None,
    exif_camera_model: Optional[str] = None,
    data_classification_default_applied: bool = False,
) -> list[str]:
    """Run all applicable frame-level checks and return a deduplicated,
    sorted list of flags.

    Individual checks that raise ``NotImplementedError`` (vendor SDK not
    bound, OpenCV not installed, etc.) are skipped silently — this function
    is meant to be called from inside an extractor that already knows what
    data it has and which checks are wired.

    Mirrors the M4 audit lesson: every unusual condition raises both a
    ``logger.warning`` AND a quality flag; the warning is the caller's
    responsibility — this aggregator just returns the flags.
    """
    flags: list[str] = []

    # Pose
    rtk = check_rtk(pose)
    if rtk:
        flags.append(rtk)

    # Illumination / BRDF
    el = check_solar_elevation(ambient)
    if el:
        flags.append(el)
    irr = check_solar_irradiance_known(ambient)
    if irr:
        flags.append(irr)

    # Environment
    wind_flag = check_wind(ambient)
    if wind_flag:
        flags.append(wind_flag)
    cold = check_ambient_temp(ambient)
    if cold:
        flags.append(cold)
    humid = check_humidity(ambient)
    if humid:
        flags.append(humid)

    # Resolution
    flags.extend(check_gsd(gsd_m_per_px))

    # Agronomic context
    flags.extend(check_growth_stage(field_context))
    crop = check_crop_type(field_context)
    if crop:
        flags.append(crop)
    inc = check_field_context_completeness(field_context)
    if inc:
        flags.append(inc)

    # Compliance — non-blocking default flag
    dc = check_data_classification_default(
        provenance, default_applied=data_classification_default_applied
    )
    if dc:
        flags.append(dc)

    # Camera identity (multispectral / hyperspectral mostly — but a
    # mismatch is worth flagging on RGB too).
    cm = check_camera_model_match(
        calibration_camera_model=calibration.get("camera_model"),
        exif_camera_model=exif_camera_model,
    )
    if cm:
        flags.append(cm)

    # Modality-specific
    if modality == "multispectral":
        flags.extend(check_panel_reflectance(
            panel_image_path=panel_image_path
                if panel_image_path is not None
                else calibration.get("panel_reflectance_image_path"),
            panel_capture_timestamp_utc=panel_capture_timestamp_utc
                if panel_capture_timestamp_utc is not None
                else calibration.get("panel_capture_timestamp_utc"),
            survey_midpoint_utc=survey_midpoint_utc,
        ))
        nuc = check_nuc_age(nuc_age_seconds_at_capture)
        if nuc:
            flags.append(nuc)
        if raw_frame is not None:
            try:
                sat = check_saturation(raw_frame)
                if sat:
                    flags.append(sat)
            except NotImplementedError:
                pass
            try:
                mb = check_motion_blur(raw_frame)
                if mb:
                    flags.append(mb)
            except NotImplementedError:
                pass

    elif modality == "hyperspectral":
        flags.extend(check_panel_reflectance(
            panel_image_path=panel_image_path
                if panel_image_path is not None
                else calibration.get("panel_reflectance_cube_path"),
            panel_capture_timestamp_utc=panel_capture_timestamp_utc
                if panel_capture_timestamp_utc is not None
                else calibration.get("panel_capture_timestamp_utc"),
            survey_midpoint_utc=survey_midpoint_utc,
        ))
        wl = check_wavelength_cal_stale(calibration)
        if wl:
            flags.append(wl)

    elif modality == "rgb":
        if raw_frame is not None:
            try:
                mb = check_motion_blur(raw_frame)
                if mb:
                    flags.append(mb)
            except NotImplementedError:
                pass
            try:
                sat = check_saturation(raw_frame, dn_max=255)
                if sat:
                    flags.append(sat)
            except NotImplementedError:
                pass

    return sorted(set(flags))


__all__ = [
    "QUALITY_FLAGS",
    "BLOCKING_FLAGS",
    "SOLAR_ELEVATION_MIN_DEG",
    "WIND_MAX_M_PER_S",
    "GSD_MAX_PLANT_COUNT_M_PER_PX",
    "GSD_MAX_INDEX_BLOCK_M_PER_PX",
    "PANEL_REFLECTANCE_STALE_SECONDS",
    "DLS_VARIANCE_THRESHOLD_PERCENT",
    "AMBIENT_TOO_COLD_C",
    "RH_TOO_HIGH_PCT",
    "GROWTH_STAGE_TOO_EARLY_BBCH",
    "GROWTH_STAGE_TOO_LATE_BBCH",
    "NUC_STALE_SECONDS",
    "WAVELENGTH_RMSE_STALE_NM",
    "check_solar_elevation",
    "check_solar_irradiance_known",
    "check_wind",
    "check_ambient_temp",
    "check_humidity",
    "check_rtk",
    "check_gsd",
    "check_growth_stage",
    "check_crop_type",
    "check_field_context_completeness",
    "check_panel_reflectance",
    "check_wavelength_cal_stale",
    "check_nuc_age",
    "check_saturation",
    "check_motion_blur",
    "check_camera_model_match",
    "check_data_classification_default",
    "check_dls_irradiance_stability",
    "collect_frame_flags",
]
