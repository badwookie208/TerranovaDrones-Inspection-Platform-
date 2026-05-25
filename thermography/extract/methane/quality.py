"""
Quality-flag detection for methane extractions.

Two scopes:
  1. Frame / scan-level — looked at by the sensor-specific extractors. Sets
     flags on a single MethaneExtraction.
  2. Survey-level — looked at after the whole mission is extracted. Sets flags
     on a survey-rollup record (out of scope for this scaffold).

cv-ml should treat any extraction with `has_blocking_quality_issue() == True`
as not-for-detection. It may still be displayed in the review UI for operator
inspection.

The flag set below is intentionally conservative. False-positives at this
gate are cheap (operator re-flies a leg); a missed leak from a corrupt frame
that snuck through is expensive (regulatory + safety).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional

# Possible quality flags. Keep this list ASCII-sortable for log greppability.
QUALITY_FLAGS: frozenset[str] = frozenset({
    # --- OGI / hyperspectral image-domain flags
    "motion_blur",
    "saturated",
    "low_contrast_background",
    "sun_glint",
    "cloud_shadow_transit",
    "frame_dropped",
    # --- Pose / nav flags
    "rtk_lost",
    "gps_dropout",
    "imu_glitch",
    # --- Environmental flags
    "wind_gust",
    "wind_too_low_for_dispersion",   # < ~0.5 m/s; plume model degenerate
    "wind_missing",
    "humidity_extreme",
    # --- Calibration flags
    "nuc_stale",                     # OGI: NUC > 5 min ago in flight
    "wavelength_cal_stale",          # hyperspectral
    "reference_cell_check_failed",   # TDLAS
    "beam_alignment_check_failed",   # TDLAS
    # --- Sensor health flags
    "detector_overtemp",
    "stirling_cooler_unstable",      # cooled MWIR only
})

# Flags that hard-block the extraction from being fed to cv-ml. Soft flags
# (e.g., low_contrast_background) are surfaced but not blocking.
BLOCKING_FLAGS: frozenset[str] = frozenset({
    "saturated",
    "frame_dropped",
    "rtk_lost",                  # leak attribution requires sub-metre fix
    "imu_glitch",
    "nuc_stale",
    "wavelength_cal_stale",
    "reference_cell_check_failed",
    "beam_alignment_check_failed",
    "stirling_cooler_unstable",
})

# Tunable thresholds. Move to a YAML under `thermography/standards/methane/`
# when the first real dataset is captured and these can be empirically chosen.
NUC_STALE_SECONDS = 300.0          # 5 minutes (microbolometer + cooled cores)
WIND_GUST_DELTA_M_S = 4.0          # gust > mean + 4 m/s flags
WIND_MIN_M_S = 0.5                 # below this, Gaussian plume model degenerate
SATURATION_FRAC_THRESHOLD = 0.001  # > 0.1% saturated pixels in ROI
MOTION_BLUR_LAPLACIAN_THRESHOLD = 100.0  # OpenCV Laplacian variance; tune later


# ---- Frame-level checks --------------------------------------------------


def check_nuc_age(nuc_age_seconds_at_capture: float) -> Optional[str]:
    """Return 'nuc_stale' if the NUC is older than threshold, else None."""
    if nuc_age_seconds_at_capture > NUC_STALE_SECONDS:
        return "nuc_stale"
    return None


def check_saturation(frame: Any, dn_max: int = 16383) -> Optional[str]:
    """
    Flag a frame as saturated if more than SATURATION_FRAC_THRESHOLD of pixels
    sit at the detector's max digital number. Pass the raw DN array, not the
    post-bg-subtract contrast array.

    Parameters
    ----------
    frame : np.ndarray
        Raw detector DN, dtype uint14 / uint16. Pre-NUC, pre-bg-subtract.
    dn_max : int
        Sensor full-well DN (default 16383 for 14-bit cooled MWIR).
    """
    # TODO: implement
    #   import numpy as np
    #   sat_frac = float((frame >= dn_max).mean())
    #   if sat_frac > SATURATION_FRAC_THRESHOLD: return "saturated"
    #   return None
    raise NotImplementedError


def check_motion_blur(frame: Any) -> Optional[str]:
    """
    Variance-of-Laplacian motion-blur estimator on the 8-bit-normalised frame.
    Below MOTION_BLUR_LAPLACIAN_THRESHOLD, flag as 'motion_blur'.
    """
    # TODO: implement using cv2.Laplacian on a normalised view of `frame`.
    raise NotImplementedError


def check_low_contrast_background(frame: Any, roi_mask: Any) -> Optional[str]:
    """
    A plume against a thermally uniform background (e.g., overcast sky on a
    bunsen burner test) has no detectable contrast. Flag if the std-dev of
    background pixels (~ROI complement) drops below a per-sensor threshold.
    """
    # TODO: implement
    raise NotImplementedError


def check_rtk(pose: Any) -> Optional[str]:
    """Return 'rtk_lost' if `pose.rtk_fix` is False, else None."""
    return None if getattr(pose, "rtk_fix", False) else "rtk_lost"


def check_wind(wind: Any) -> list[str]:
    """
    Wind-condition flags. Returns 0..N flags.
      - 'wind_missing' if `wind is None`
      - 'wind_too_low_for_dispersion' if speed < WIND_MIN_M_S
      - 'wind_gust' if gust - speed > WIND_GUST_DELTA_M_S
    """
    flags: list[str] = []
    if wind is None:
        return ["wind_missing"]
    if wind.speed_m_s < WIND_MIN_M_S:
        flags.append("wind_too_low_for_dispersion")
    if wind.gust_m_s is not None and (wind.gust_m_s - wind.speed_m_s) > WIND_GUST_DELTA_M_S:
        flags.append("wind_gust")
    return flags


def check_humidity(ambient: dict) -> Optional[str]:
    """
    Humidity extremes both wreck 3.3 µm OGI contrast (water vapour absorbs in
    the same band) and degrade hyperspectral retrievals. Flag > 90% or < 10%.
    """
    rh = ambient.get("rh_percent")
    if rh is None:
        return None
    if rh > 90.0 or rh < 10.0:
        return "humidity_extreme"
    return None


# ---- Aggregator ----------------------------------------------------------


def collect_frame_flags(
    *,
    pose: Any,
    wind: Any,
    ambient: dict,
    nuc_age_seconds_at_capture: Optional[float] = None,
    raw_frame: Any = None,
    roi_mask: Any = None,
) -> list[str]:
    """
    Run all applicable frame-level checks and return a deduplicated, sorted
    list of flags. Individual checks that error out (e.g., raw_frame=None)
    are skipped silently; this function is meant to be called from inside an
    extractor that already knows what data it has.
    """
    flags: list[str] = []

    rtk = check_rtk(pose)
    if rtk:
        flags.append(rtk)

    flags.extend(check_wind(wind))

    hum = check_humidity(ambient)
    if hum:
        flags.append(hum)

    if nuc_age_seconds_at_capture is not None:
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
        if roi_mask is not None:
            try:
                lc = check_low_contrast_background(raw_frame, roi_mask)
                if lc:
                    flags.append(lc)
            except NotImplementedError:
                pass

    return sorted(set(flags))


__all__ = [
    "QUALITY_FLAGS",
    "BLOCKING_FLAGS",
    "NUC_STALE_SECONDS",
    "WIND_GUST_DELTA_M_S",
    "WIND_MIN_M_S",
    "check_nuc_age",
    "check_saturation",
    "check_motion_blur",
    "check_low_contrast_background",
    "check_rtk",
    "check_wind",
    "check_humidity",
    "collect_frame_flags",
]
