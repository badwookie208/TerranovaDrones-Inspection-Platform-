"""
Solar PV thermal extraction contract.

This is the *only* module ``cv-ml`` should import from when consuming solar
thermal extractions for downstream detection. The fields, units, and
semantics defined here are stable — changes here are breaking changes.

Why a single contract type across two very different input shapes
-----------------------------------------------------------------
Solar PV thermography in production runs over two physically distinct
acquisitions:

1. **DJI R-JPEG per-frame** (DJI M3T / H30T / H20T / M30T). Embedded raw
   thermal payload, inverted via the DJI Thermal SDK using each frame's own
   Planck-equation constants (R, B, F, O) and operator-set environment
   (ε, Trefl, ambient T, RH, distance). One ``SolarThermalExtraction`` per
   image, no CRS attached — pose-only.

2. **Validated radiometric orthomosaic**. A float32 GeoTIFF in °C that has
   already passed ``tnv.validate.validate_ortho`` (single-band float32,
   plausible value range, GSD <= IEC TS 62446-3 limit). One
   ``SolarThermalExtraction`` per tile (1024x1024 with 64-px overlap).

A single contract type means downstream ``cv-ml`` only branches on
``source_type`` for spatial-context fields (CRS / geotransform / tile bounds);
the temperature array shape and dtype are identical and the detector head
sees a uniform input. The IEC severity rules engine (``tnv/classify.py``)
also runs on the calibrated °C array regardless of source.

Note on what is NOT here
------------------------
- No severity tier. Severity for solar is ΔT-vs-reference, computed
  downstream in ``tnv/classify.py`` from the IEC thresholds in
  ``config/iec_thresholds.toml`` after ``cv-ml`` returns module polygons and
  classifications.
- No production-loss estimate. That lives in ``tnv/production_loss.py``.
- No detection results. ``cv-ml`` writes those onto a sibling contract.

Standards basis
---------------
- IEC TS 62446-3 (Photovoltaic systems - Outdoor infrared thermography)
- IEC 62446-1 (Photovoltaic systems - Requirements for testing, documentation
  and maintenance)
- IEA PVPS T13-10 (Review on IR and EL imaging for PV field applications)
"""
from __future__ import annotations

import logging
import math

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Optional

# Lazy heavy imports — see methane/contract.py for rationale. This module
# must stay importable from a thin scheduler worker without rasterio / numpy.
try:  # pragma: no cover - import-time convenience only
    import numpy as np  # noqa: F401
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Source-type discriminator
# ---------------------------------------------------------------------------

SourceType = Literal["rjpeg_frame", "validated_ortho"]


# ---------------------------------------------------------------------------
# IEC threshold constants — exposed for downstream gating / reporting
# ---------------------------------------------------------------------------
# These are the canonical numerical thresholds drawn from the IEC standards.
# Downstream modules (cv-ml, tnv.classify, the review UI) should import these
# rather than re-encoding the numbers, so a single edit here updates the
# whole platform's IEC compliance behaviour.

IEC_MIN_IRRADIANCE_W_PER_M2: float = 600.0
"""IEC 62446-1 §10.2: minimum plane-of-array irradiance for a quantitative
ΔT thermal inspection. Below this, string current is low enough that fault
signatures are not reliably detectable."""

IEC_MAX_WIND_M_S: float = 4.0
"""IEC 62446-1 §10.2: maximum sustained wind speed during inspection.
Above this, convective cooling washes out the hotspot signal."""

IEC_TS_62446_3_MAX_GSD_M_PER_PX: float = 0.05
"""IEC TS 62446-3 §6.4: maximum permitted ground sample distance for
cell-level anomaly detection. 5 cm/px hard ceiling; 3 cm/px preferred for
single-cell hotspot work."""


# ---------------------------------------------------------------------------
# Frozen sub-records
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SolarCapturePose:
    """
    Platform + gimbal pose at R-JPEG capture time.

    Lat / lon are WGS84 (EPSG:4326). Altitude is height above the WGS84
    ellipsoid in metres; conversion to AGL is done downstream against the
    site DEM. Attitude angles are degrees, right-hand rule, with yaw
    measured clockwise from true north (standard aviation convention).

    ``rtk_fix`` matters: if False, the module-to-detection mapping can drift
    by metres and a hot string may be misattributed to its neighbour. The
    ``rtk_lost`` quality flag is raised when this is False.

    Attributes
    ----------
    lat_deg, lon_deg : float
        WGS84 geographic coordinates of the drone at exposure time.
    alt_m_wgs84 : float
        Height above WGS84 ellipsoid in metres.
    yaw_deg, pitch_deg, roll_deg : float
        Platform attitude in degrees (true-north reference for yaw).
    gimbal_yaw_deg, gimbal_pitch_deg, gimbal_roll_deg : float | None
        Gimbal angles relative to platform body frame; needed to reconstruct
        the boresight ray for ortho-rectification of per-frame detections.
    rtk_fix : bool
        True if the receiver reported an RTK-fixed solution at exposure.
    horizontal_accuracy_m, vertical_accuracy_m : float | None
        1-sigma reported uncertainties from the receiver.
    """

    lat_deg: float
    lon_deg: float
    alt_m_wgs84: float
    yaw_deg: float
    pitch_deg: float
    roll_deg: float
    rtk_fix: bool
    gimbal_yaw_deg: Optional[float] = None
    gimbal_pitch_deg: Optional[float] = None
    gimbal_roll_deg: Optional[float] = None
    horizontal_accuracy_m: Optional[float] = None
    vertical_accuracy_m: Optional[float] = None


@dataclass(frozen=True)
class SolarAmbient:
    """
    Environmental conditions at capture time. IEC inspection validity gates.

    Per IEC 62446-1 §10.2 a quantitative thermal inspection requires
    irradiance >= 600 W/m^2 and wind <= 4 m/s. Both are recorded here so
    ``solar.quality.collect_environment_flags`` can emit the matching
    quality flags. ``None`` for irradiance or wind means "operator did not
    record" — those raise ``irradiance_unknown`` rather than passing
    silently.

    Attributes
    ----------
    air_temp_c : float
        Ambient air temperature in degrees Celsius. Required.
    irradiance_w_per_m2 : float | None
        Plane-of-array irradiance, W/m^2. IEC requires >= 600 for a valid
        ΔT inspection. ``None`` -> ``irradiance_unknown`` flag.
    wind_avg_m_per_s : float | None
        Mean wind speed over the inspection leg, m/s. IEC requires <= 4.
    wind_gust_m_per_s : float | None
        Peak gust over the inspection leg, m/s.
    rh_percent : float | None
        Relative humidity at site, percent. Feeds atmospheric transmission
        correction for per-frame R-JPEG paths.
    pressure_hpa : float | None
        Atmospheric pressure, hPa. Same role as RH for atmospheric
        transmission.
    """

    air_temp_c: float
    irradiance_w_per_m2: Optional[float] = None
    wind_avg_m_per_s: Optional[float] = None
    wind_gust_m_per_s: Optional[float] = None
    rh_percent: Optional[float] = None
    pressure_hpa: Optional[float] = None


@dataclass(frozen=True)
class SolarCalibration:
    """
    Camera + thermal calibration state at the time of capture.

    For per-frame R-JPEG, this is the parameter set actually written into
    the EXIF / XMP by the operator (and stamped onto the embedded raw
    thermal payload by the SDK). For an ortho, this is the per-mission
    canonical parameter set used by Terra / Pix4D during radiometric
    processing.

    Attributes
    ----------
    emissivity : float
        Per-IEC TS 62446-3 Annex A, 0.85 is the conservative default for
        anti-reflective-coated glass; some manufacturers spec 0.88-0.90.
        Override via ``site.toml -> [acquisition].emissivity``. Values
        outside [0.80, 0.95] raise ``emissivity_out_of_range``.
    reflected_apparent_temp_c : float
        The "Trefl" parameter. For outdoor PV under clear sky this is
        typically ambient air temperature for daytime inspections (sky
        contribution is small at solar elevation > 30°). For very clear,
        cold conditions a measured crumpled-foil reference is preferred.
        IEC factory default of 25 °C is almost always wrong — flagged
        upstream by ``tnv.ingest.audit_folder``.
    sensor_calibration_id : str
        Vendor-issued calibration identifier (e.g.
        ``"M3T-SN12345-2026-03-cal"``). Recorded for traceability against
        any field re-calibration.
    calibration_date_utc : datetime
        UTC date the sensor calibration was issued.
    camera_model : str
        Normalised camera family. One of ``"M3T"``, ``"H30T"``, ``"H20T"``,
        ``"M30T"``, ``"XT2"``. Matches the keys in
        ``tnv.ingest.KNOWN_THERMAL_CAMERAS``.
    nuc_last_done_utc : datetime | None
        Last non-uniformity correction. R-JPEG only; orthos already have
        per-frame NUC baked in by Terra and this is None.
    """

    emissivity: float
    reflected_apparent_temp_c: float
    sensor_calibration_id: str
    calibration_date_utc: datetime
    camera_model: str
    nuc_last_done_utc: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Canonical extraction record
# ---------------------------------------------------------------------------


@dataclass
class SolarThermalExtraction:
    """
    The canonical solar PV thermal-extraction record consumed by ``cv-ml``.

    One ``SolarThermalExtraction`` corresponds to one logical capture unit:

      - ``"rjpeg_frame"``     -> one R-JPEG image (full thermal array).
      - ``"validated_ortho"`` -> one tile of a validated radiometric ortho.

    cv-ml branches on ``source_type`` only for spatial-context fields. The
    ``data`` payload is the same shape regardless: an ``(H, W)`` float32
    array in degrees Celsius.

    +-------------------+--------------------------+-------------------------+
    | source_type       | data                     | spatial context         |
    +-------------------+--------------------------+-------------------------+
    | "rjpeg_frame"     | np.ndarray (H, W) float32| capture_pose only       |
    |                   | full thermal frame in °C | crs / geotransform=None |
    +-------------------+--------------------------+-------------------------+
    | "validated_ortho" | np.ndarray (H, W) float32| crs, geotransform,      |
    |                   | one tile in °C           | tile_bounds populated   |
    +-------------------+--------------------------+-------------------------+

    Attributes
    ----------
    source_type : SourceType
        ``"rjpeg_frame"`` or ``"validated_ortho"``. cv-ml branches on this.
    data : np.ndarray
        Float32 temperature array in °C. Shape ``(H, W)`` for both paths.
        For ortho tiles, the standard tile size is 1024x1024 with 64-px
        overlap (see ``solar.ortho.extract_tiles``); the actual shape may
        be smaller at right / bottom edges.
    crs : str | None
        EPSG-style CRS string for ortho tiles (typically ``"EPSG:4326"``
        or a UTM zone). ``None`` for ``"rjpeg_frame"`` (no rectified
        coordinate frame yet — the boresight ray needs DEM intersection).
    geotransform : tuple[float, ...] | None
        Rasterio-style affine transform ``(a, b, c, d, e, f)`` for the
        tile (pixel -> CRS units). Lets cv-ml convert pixel coordinates to
        world coordinates without re-opening the source GeoTIFF.
        ``None`` for ``"rjpeg_frame"``.
    tile_bounds : tuple[float, float, float, float] | None
        ``(minx, miny, maxx, maxy)`` in CRS units. Precomputed convenience
        — same information as ``geotransform`` + array shape. ``None`` for
        ``"rjpeg_frame"``.
    gsd_m_per_px : float
        Ground sample distance in metres per pixel. For ortho tiles this
        is the validated GSD from rasterio metadata; for R-JPEG it is
        derived from altitude AGL, focal length, and pixel pitch
        (computed in ``solar.rjpeg``). Must satisfy
        ``gsd_m_per_px <= IEC_TS_62446_3_MAX_GSD_M_PER_PX`` for a passing
        inspection; otherwise the ``gsd_too_coarse`` flag is raised.
    capture_timestamp_utc : datetime
        UTC instant of the underlying capture. For ortho tiles this is
        the mission start (or, when available, the median of contributing
        per-frame timestamps).
    capture_pose : SolarCapturePose | None
        Drone pose for ``"rjpeg_frame"``. ``None`` for ``"validated_ortho"``
        (the tile centre is derivable from ``geotransform`` + shape).
    ambient : SolarAmbient
        Environmental record (IEC validity gates). Always required.
    calibration : SolarCalibration
        Sensor + radiometric calibration state. Always required.
    quality_flags : list[str]
        Subset of ``solar.quality.QUALITY_FLAGS`` raised for this
        extraction. Empty list means clean. Use
        :meth:`has_blocking_quality_issue` to test against
        ``BLOCKING_FLAGS``.
    provenance : dict
        Required keys:

          ``raw_paths``         : list[str]   absolute paths to source files
          ``raw_sha256``        : dict[str, str]  path -> sha256 hex digest
          ``extractor_version`` : str         this module's ``__version__``
          ``extractor_params``  : dict        algorithmic params (tile size,
                                              overlap, mode flags)
          ``model_version``     : str | None  reserved for cv-ml (set None
                                              by thermography)
          ``tenant_id``         : str         platform working agreement #2
          ``site_id``           : str
          ``mission_id``        : str

        Non-empty ``tenant_id``, ``site_id``, ``mission_id`` are enforced
        in ``__post_init__``.
    """

    source_type: SourceType
    data: Any  # np.ndarray (H, W) float32 — kept Any to avoid forcing numpy import
    crs: Optional[str]
    geotransform: Optional[tuple[float, ...]]
    tile_bounds: Optional[tuple[float, float, float, float]]
    gsd_m_per_px: float
    capture_timestamp_utc: datetime
    capture_pose: Optional[SolarCapturePose]
    ambient: SolarAmbient
    calibration: SolarCalibration
    quality_flags: list[str] = field(default_factory=list)
    provenance: dict = field(default_factory=dict)

    # ---- Validation -------------------------------------------------------

    def __post_init__(self) -> None:
        """Lightweight invariants; raise on contract violation."""
        # Snapshot provenance so __post_init__ never mutates the caller's
        # dict. Callers that re-use the same literal across multiple
        # extractions, or that assert provenance has exactly N keys, get
        # bitten otherwise. The setdefault below applies to the snapshot.
        self.provenance = dict(self.provenance)

        if self.source_type not in ("rjpeg_frame", "validated_ortho"):
            raise ValueError(
                "source_type must be 'rjpeg_frame' or 'validated_ortho', "
                f"got {self.source_type!r}"
            )

        # Spatial-context fields by source type.
        if self.source_type == "validated_ortho":
            if self.crs is None:
                raise ValueError(
                    "validated_ortho extractions must carry a CRS — "
                    "tnv.validate.validate_ortho enforces CRS presence upstream."
                )
            if self.geotransform is None:
                raise ValueError(
                    "validated_ortho extractions must carry a geotransform."
                )
            if self.tile_bounds is None:
                raise ValueError(
                    "validated_ortho extractions must carry tile_bounds."
                )
        else:  # rjpeg_frame
            if self.capture_pose is None:
                raise ValueError(
                    "rjpeg_frame extractions must carry a capture_pose."
                )

        # gsd must be > 0; gsd vs IEC threshold is a quality flag (warn),
        # not a contract violation (raise) — let it through with the flag.
        if self.gsd_m_per_px <= 0.0:
            raise ValueError(
                f"gsd_m_per_px must be positive, got {self.gsd_m_per_px!r}"
            )

        # Provenance required keys (working agreements #2, #4, #6).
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

        # Tenant isolation: non-empty IDs required.
        for key in ("tenant_id", "site_id", "mission_id"):
            val = self.provenance.get(key)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(
                    f"provenance[{key!r}] must be a non-empty string "
                    "(tenant isolation working agreement)"
                )

        # model_version is reserved for cv-ml — must be present (even if None).
        self.provenance.setdefault("model_version", None)

    # ---- Convenience -----------------------------------------------------

    def has_blocking_quality_issue(self) -> bool:
        """Return True if any flag on this extraction is in BLOCKING_FLAGS.

        cv-ml should skip detection on extractions where this returns True,
        but should still surface them in the review UI so the operator can
        see *why* a frame / tile was not analysed.
        """
        from .quality import BLOCKING_FLAGS

        return any(f in BLOCKING_FLAGS for f in self.quality_flags)


__all__ = [
    "SourceType",
    "SolarCapturePose",
    "SolarAmbient",
    "SolarCalibration",
    "SolarThermalExtraction",
    "IEC_MIN_IRRADIANCE_W_PER_M2",
    "IEC_MAX_WIND_M_S",
    "IEC_TS_62446_3_MAX_GSD_M_PER_PX",
]


logger = logging.getLogger(__name__)


#: Bounds a GSD calibration factor must sit inside to be believed. A calibration
#: is a CORRECTION, not a rescue: measured 2026-08-30 the worst real sortie was
#: 0.903 (block 087, 2026-08-11, ~11% high), and the four flights of the
#: following sortie sat at 0.94-1.00. Anything outside these bounds is a wrong
#: camera, a wrong altitude unit or a typo, none of which a silent multiply
#: should paper over.
_GSD_CALIBRATION_MIN = 0.75
_GSD_CALIBRATION_MAX = 1.3333


def normalised_gsd_calibration(value: "Optional[float]") -> "Optional[float]":
    """The one place a GSD calibration is validated. ``None`` when there isn't one.

    Every consumer routes through this so the factor cannot be believed by one
    caller and rejected by another — the same "one quantity derived in two
    places will drift" failure the module-width floor already had to fix.

    Refuses, all to ``None`` (uncalibrated, i.e. exactly today's behaviour):

    * non-numbers, NaN, infinities;
    * **booleans** — TOML ``true`` is a Python ``int``, so an unguarded
      ``gsd_calibration = true`` would multiply the GSD by 1.0 and read as a
      deliberate no-correction calibration. That is the failure path producing
      the value that means *fine*;
    * anything outside ``[_GSD_CALIBRATION_MIN, _GSD_CALIBRATION_MAX]``.

    ``1.0`` is **allowed and meaningful**: it says a sortie was calibrated and
    needed no correction, which is a different claim from never having been
    calibrated. :func:`crop_grid_version` keeps the two distinguishable.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    v = float(value)
    if not math.isfinite(v):
        return None
    if not (_GSD_CALIBRATION_MIN <= v <= _GSD_CALIBRATION_MAX):
        logger.warning(
            "gsd_calibration=%r is outside the plausible range [%.2f, %.2f]; "
            "ignoring it and leaving the GSD uncalibrated. A calibration this "
            "far out is a wrong camera or a wrong unit, not a correction.",
            value, _GSD_CALIBRATION_MIN, _GSD_CALIBRATION_MAX,
        )
        return None
    return v
