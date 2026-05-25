"""
Methane extraction contract.

This is the *only* module that `cv-ml` should import from when consuming methane
extractions. Everything else in `thermography/extract/methane/` is implementation
detail and may change. Field names, units, and semantics in this file are stable
and changes here are breaking changes.

Why a single contract type across three very different sensor families
---------------------------------------------------------------------
OGI (cooled MWIR video), TDLAS (point ppm-m measurements), and hyperspectral
column-density retrievals are physically very different signals. The downstream
detector should not have to care about which one it is reading beyond branching
on `sensor_type` for the data shape. Everything else — pose, wind, ambient,
calibration, provenance — is identical across all three because they all need
the same context to produce a defensible quantitative answer.

Note on what is NOT here
-------------------------
- No emissivity (ε) field. Methane detection is absorption-based in the 3.2-3.4 µm
  band; ε is a ΔT-thermography concept and would be misleading here. See
  README.md "Methane is not ΔT" for why this matters.
- No reflected apparent temperature. Same reason.
- No severity tier. Severity for methane is computed downstream from
  (concentration x wind x distance) using a Gaussian-plume or LDAR-equivalent
  model — that lives in `thermography/classify/methane.py` (not yet written).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Optional, Union

# These imports are documented as the expected runtime types but kept lazy /
# stringified in annotations so this module can be imported without the heavy
# scientific stack present (e.g., from a thin scheduler worker).
try:  # pragma: no cover - import-time convenience only
    import numpy as np
    import geopandas as gpd
    from scipy import sparse as scipy_sparse  # noqa: F401
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]
    gpd = None  # type: ignore[assignment]


SensorType = Literal["ogi", "tdlas", "hyperspectral"]

# Allowed `units` strings, by sensor type. Keep this exhaustive — cv-ml branches
# on it, so a typo here is silently corrupting downstream models.
ALLOWED_UNITS: dict[SensorType, tuple[str, ...]] = {
    "ogi":           ("contrast_ratio", "absorption_delta"),
    "tdlas":         ("ppm_m",),
    "hyperspectral": ("ppm_m", "mol_per_m2"),
}


@dataclass(frozen=True)
class WindVector:
    """
    Wind state at capture time.

    Direction is **direction wind is coming FROM**, in degrees clockwise from
    true north (the meteorological convention — a "north wind" has direction=0).
    Source is recorded so downstream rate-estimation can weight uncertainty:
    onboard anemometer is best, met station within ~5 km is acceptable, HRRR
    forecast is worst (used only as a last-resort fallback).

    Attributes
    ----------
    speed_m_s : float
        Wind speed in metres per second.
    direction_deg_from : float
        Direction the wind is coming from, [0, 360), meteorological convention.
    source : Literal["onboard_anemometer", "nearest_met_station", "hrrr_forecast"]
        Provenance of the measurement. Influences quality weighting downstream.
    measured_at_utc : datetime
        UTC timestamp the wind value was measured / forecast valid time.
    height_agl_m : float | None
        Height above ground level of the measurement. None when unknown
        (typical for onboard anemometers mounted on the drone itself; the drone
        altitude is then a usable proxy).
    gust_m_s : float | None
        Peak gust over the preceding 60 s, if instrumented. Used by quality.py
        to set the "wind_gust" flag.
    """

    speed_m_s: float
    direction_deg_from: float
    source: Literal["onboard_anemometer", "nearest_met_station", "hrrr_forecast"]
    measured_at_utc: datetime
    height_agl_m: Optional[float] = None
    gust_m_s: Optional[float] = None


@dataclass(frozen=True)
class CapturePose:
    """
    Platform pose at capture time. RTK-grade when available.

    Lat/lon in WGS84 (EPSG:4326). Altitude is height above WGS84 ellipsoid in
    metres; convert to AGL using a DEM downstream if needed. Attitude angles in
    degrees, right-hand rule, with yaw measured clockwise from true north.

    `rtk_fix` is the most important field here: if False, the geolocation
    uncertainty inflates by an order of magnitude and the detection cannot be
    reliably attributed to a specific piece of equipment on the ground.
    """

    lat_deg: float
    lon_deg: float
    alt_m_wgs84: float
    yaw_deg: float
    pitch_deg: float
    roll_deg: float
    rtk_fix: bool
    horizontal_accuracy_m: Optional[float] = None
    vertical_accuracy_m: Optional[float] = None


@dataclass
class MethaneExtraction:
    """
    The canonical methane-extraction record consumed by `cv-ml`.

    One `MethaneExtraction` corresponds to one logical capture unit:
      - OGI:           one cleaned video frame (post bg-subtract, post motion comp).
      - TDLAS:         one survey leg's worth of points (sparse vector / GeoDataFrame).
      - Hyperspectral: one retrieved cube slice (typically one push-broom swath).

    cv-ml MUST branch on `sensor_type` to interpret `data`:

    +-----------------+--------------------------------------------+-------------------+
    | sensor_type     | type(data)                                 | units             |
    +-----------------+--------------------------------------------+-------------------+
    | "ogi"           | np.ndarray, shape (H, W), float32          | "contrast_ratio"  |
    |                 |                                            | or                |
    |                 |                                            | "absorption_delta"|
    +-----------------+--------------------------------------------+-------------------+
    | "tdlas"         | gpd.GeoDataFrame with columns:             | "ppm_m"           |
    |                 |   t_utc, lat, lon, alt_m, ppm_m,           |                   |
    |                 |   beam_path_m, beam_origin_xyz,            |                   |
    |                 |   beam_target_xyz, quality                 |                   |
    |                 | geometry = Point(lon, lat) in EPSG:4326    |                   |
    +-----------------+--------------------------------------------+-------------------+
    | "hyperspectral" | np.ndarray, shape (H, W), float32          | "ppm_m" or        |
    |                 | (column density per pixel)                 | "mol_per_m2"      |
    +-----------------+--------------------------------------------+-------------------+

    Attributes
    ----------
    sensor_type : SensorType
        Which family this extraction came from. cv-ml branches on this.
    data : np.ndarray | gpd.GeoDataFrame | scipy.sparse.spmatrix
        Sensor-dependent payload. See table above.
    units : str
        One of `ALLOWED_UNITS[sensor_type]`. Validated in `__post_init__`.
    capture_timestamp_utc : datetime
        UTC instant the underlying frame / scan / push-broom line was captured.
        For OGI, this is the centre frame of the temporal window used in
        background subtraction.
    capture_pose : CapturePose
        Platform pose at `capture_timestamp_utc`.
    wind : WindVector | None
        Wind state attached at extraction time per the fallback chain documented
        in this module's `attach_wind()`. None means the chain failed entirely
        (no onboard, no met station, no HRRR) — cv-ml must flag this and refuse
        to compute flow rates downstream, though detection itself is still
        valid.
    ambient : dict
        Required keys: "air_temp_c" (float), "rh_percent" (float),
        "pressure_hpa" (float). Optional: "solar_zenith_deg" (float, for
        hyperspectral path-radiance), "ground_albedo_swir" (float).
    calibration : dict
        Required keys:
          "sensor_calibration_id": str   (vendor-issued, e.g. "GF77-SN12345-2026-03")
          "calibration_date_utc":  datetime
        For OGI also:
          "nuc_last_done_utc":     datetime  (non-uniformity correction)
          "nuc_age_seconds_at_capture": float
        For hyperspectral also:
          "wavelength_cal_id":     str
          "wavelength_rmse_nm":    float
        For TDLAS also:
          "reference_cell_check_passed": bool
          "beam_alignment_check_passed": bool
    quality_flags : list[str]
        Flags raised by `quality.py`. Possible values are enumerated in
        quality.QUALITY_FLAGS. Empty list means no issues.
    provenance : dict
        Required keys:
          "raw_paths":           list[str]   (absolute paths to source files)
          "raw_sha256":          dict[str, str]  (path -> sha256 hex)
          "extractor_version":   str  (this module's __version__)
          "extractor_params":    dict  (algorithmic params, e.g. bg-window size)
          "model_version":       str | None  (reserved for cv-ml; thermography
                                              should set this to None)
          "tenant_id":           str  (working agreement #2)
          "site_id":             str
          "mission_id":          str
    """

    sensor_type: SensorType
    data: Any  # np.ndarray | gpd.GeoDataFrame | scipy.sparse.spmatrix
    units: str
    capture_timestamp_utc: datetime
    capture_pose: CapturePose
    wind: Optional[WindVector]
    ambient: dict
    calibration: dict
    quality_flags: list[str] = field(default_factory=list)
    provenance: dict = field(default_factory=dict)

    # ---- Validation -------------------------------------------------------

    def __post_init__(self) -> None:
        """Light-weight invariants; raise on contract violation."""
        # Snapshot provenance so __post_init__'s setdefault below does not
        # mutate the caller's dict (mirror of the solar contract's M5 fix).
        self.provenance = dict(self.provenance)

        if self.sensor_type not in ALLOWED_UNITS:
            raise ValueError(
                f"sensor_type must be one of {list(ALLOWED_UNITS)}, "
                f"got {self.sensor_type!r}"
            )
        if self.units not in ALLOWED_UNITS[self.sensor_type]:
            raise ValueError(
                f"units={self.units!r} not allowed for sensor_type={self.sensor_type!r}. "
                f"Expected one of {ALLOWED_UNITS[self.sensor_type]}."
            )

        # Ambient required keys
        for key in ("air_temp_c", "rh_percent", "pressure_hpa"):
            if key not in self.ambient:
                raise ValueError(f"ambient is missing required key {key!r}")

        # Provenance required keys (working agreements #2, #4, #6)
        for key in (
            "raw_paths",
            "raw_sha256",
            "extractor_version",
            "extractor_params",
            "tenant_id",
            "site_id",
            "mission_id",
        ):
            if key not in self.provenance:
                raise ValueError(f"provenance is missing required key {key!r}")
        # model_version is reserved for cv-ml — must be present (even if None).
        self.provenance.setdefault("model_version", None)

        # Calibration required keys (common)
        for key in ("sensor_calibration_id", "calibration_date_utc"):
            if key not in self.calibration:
                raise ValueError(f"calibration is missing required key {key!r}")

        # Sensor-specific calibration keys
        if self.sensor_type == "ogi":
            for key in ("nuc_last_done_utc", "nuc_age_seconds_at_capture"):
                if key not in self.calibration:
                    raise ValueError(
                        f"OGI calibration is missing required key {key!r}"
                    )
        elif self.sensor_type == "hyperspectral":
            for key in ("wavelength_cal_id", "wavelength_rmse_nm"):
                if key not in self.calibration:
                    raise ValueError(
                        f"Hyperspectral calibration is missing required key {key!r}"
                    )
        elif self.sensor_type == "tdlas":
            for key in (
                "reference_cell_check_passed",
                "beam_alignment_check_passed",
            ):
                if key not in self.calibration:
                    raise ValueError(
                        f"TDLAS calibration is missing required key {key!r}"
                    )

    # ---- Convenience ------------------------------------------------------

    def has_blocking_quality_issue(self) -> bool:
        """Return True if any quality flag in `quality_flags` is blocking."""
        from .quality import BLOCKING_FLAGS

        return any(f in BLOCKING_FLAGS for f in self.quality_flags)


__all__ = [
    "SensorType",
    "ALLOWED_UNITS",
    "WindVector",
    "CapturePose",
    "MethaneExtraction",
]
