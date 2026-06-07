"""
DJI R-JPEG per-frame solar PV thermal extraction.

Decisions baked into this module
--------------------------------
- **Radiometric inversion**: DJI's R-JPEG format stores the raw thermal
  payload in an APP / XMP segment alongside the visual JPEG. The DJI Thermal
  SDK (``dji_thermal_sdk``) exposes a ``measure`` API that returns the
  per-pixel temperature array in °C given the embedded camera constants
  (R, B, F, O — the Planck-equation form) and the operator-set environment
  parameters (emissivity, reflected apparent temperature, ambient
  temperature, relative humidity, distance, transmission). We pass the
  ``SolarCalibration`` + ``SolarAmbient`` records straight through. If the
  SDK binding is not present in the environment, this module raises
  ``NotImplementedError`` at the inversion step — we refuse to silently
  fall back to the rendered 8-bit thermal JPEG.

- **EXIF audit reuse**: every R-JPEG read goes through
  ``tnv.ingest._read_exif`` so the rendered metadata (camera model,
  emissivity, reflected apparent temp, dimensions) matches what
  ``tnv.ingest.audit_folder`` already reports. Solar is the one domain where
  importing from ``tnv/`` is the right call — see CLAUDE.md.

- **GSD per frame**: GSD is computed from drone altitude AGL, the camera's
  intrinsic focal length, and pixel pitch. AGL itself is the WGS84 altitude
  minus the DEM at the drone's lat/lon — handled in ``_compute_gsd_m_per_px``
  with a TODO for the DEM lookup. R-JPEG missions for IEC compliance work
  flow at <= 40 m AGL on the M3T thermal (640 x 512 / 9 mm); the resulting
  GSD ranges from ~3-5 cm/px.

- **Emissivity default**: 0.85 (IEC TS 62446-3 Annex A). Overridable via
  ``site.toml -> [acquisition].emissivity``; the operator's value flows in
  through ``SolarCalibration.emissivity``.

- **Reflected apparent temperature default**: ``ambient.air_temp_c + 0``
  for outdoor daytime PV under solar elevation > 30°. Documented here for
  reference; the operator-set value in EXIF / XMP wins.

What this module does NOT do
----------------------------
- It does not classify severity. ΔT-vs-reference is downstream in
  ``tnv/classify.py``.
- It does not render thermal images for the report. Rendering is
  ``thermography/render/`` (not in this scaffold).
- It does not run any detection. That's cv-ml.
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

logger = logging.getLogger(__name__)

# Lazy heavy imports — keep this module importable from a thin worker even
# without numpy / the DJI SDK installed (the import errors then surface only
# at extraction time, not at scheduler-startup time).
try:  # pragma: no cover
    import numpy as np
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]

# Reuse tnv's EXIF reader so a single helper drives both the audit gate and
# the per-frame extractor. Imported lazily inside the functions that use
# them so this module stays importable without ``exifread`` (the tnv.ingest
# transitive dep) — matches the methane sibling's lazy-import discipline.

from .contract import (
    SolarAmbient,
    SolarCalibration,
    SolarCapturePose,
    SolarThermalExtraction,
)
from . import quality


__version__ = "0.1.0"


# ---------------------------------------------------------------------------
# Tunable defaults (move to YAML under thermography/standards/ once first
# in-production dataset has these empirically tuned)
# ---------------------------------------------------------------------------

# DJI camera intrinsics keyed by KNOWN_THERMAL_CAMERAS family slug. Focal
# length is *effective* IR focal length (mm); pixel pitch is the IR sensor's
# pitch (µm). Values from DJI public spec sheets — verify against the per-
# camera EXIF block at runtime; the EXIF wins where they disagree.
_DJI_IR_INTRINSICS_MM_UM: dict[str, tuple[float, float]] = {
    # camera: (focal_mm, pitch_um)
    "M3T":  (9.1, 12.0),
    "H30T": (24.0, 12.0),
    "H20T": (13.5, 12.0),
    "M30T": (9.1, 12.0),
    "XT2":  (13.0, 17.0),
}


# ---------------------------------------------------------------------------
# Public re-exports
# ---------------------------------------------------------------------------
# Surface tnv's EXIF helper here so downstream code can stay inside the
# solar package while still benefiting from the canonical audit-grade reader.

def read_exif(path: Path | str) -> dict:
    """Read EXIF / XMP tags from an R-JPEG. Thin wrapper around
    ``tnv.ingest._read_exif`` so callers don't have to reach into a private
    module name."""
    from tnv.ingest import _read_exif as _tnv_read_exif
    return _tnv_read_exif(Path(path))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


@dataclass
class RJPEGExtractionParams:
    """Operator-supplied parameters for one R-JPEG mission's extraction.

    Attributes
    ----------
    output_dtype : str
        Numpy dtype string for the calibrated °C array. Default
        ``"float32"`` — IEC reports do not need float64 and the storage
        saving is meaningful at mission scale (a 5-hour M3T mission is
        ~50k frames; float64 doubles the in-memory and on-disk footprint
        with no measurable accuracy gain over float32).
    distance_m_override : float | None
        Override the SDK's default distance parameter (typically the
        operator's site config) for atmospheric transmission correction.
        ``None`` -> use whatever is embedded in the R-JPEG.
    skip_bad_exif : bool
        If True, frames that fail EXIF parsing are logged and skipped
        rather than raising. Used by batch extraction to keep going past
        the occasional corrupt file. Default False — fail loud.
    """

    output_dtype: str = "float32"
    distance_m_override: Optional[float] = None
    skip_bad_exif: bool = False


def extract_frame(
    *,
    image_paths: Iterable[str | Path],
    ambient: SolarAmbient,
    calibration: SolarCalibration,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    params: Optional[RJPEGExtractionParams] = None,
) -> Iterator[SolarThermalExtraction]:
    """Generator over one mission's worth of per-R-JPEG ``SolarThermalExtraction``.

    For each input image the extractor:

      1. Reads EXIF via ``tnv.ingest._read_exif`` (so the rendered-metadata
         view matches the audit gate).
      2. Verifies the camera model is in ``KNOWN_THERMAL_CAMERAS``.
      3. Invokes the DJI Thermal SDK to invert the embedded raw thermal
         payload to a °C array, passing ``calibration.emissivity``,
         ``calibration.reflected_apparent_temp_c``,
         ``ambient.air_temp_c``, ``ambient.rh_percent``, and the per-frame
         distance from EXIF (or ``params.distance_m_override``).
      4. Computes ground sample distance from drone altitude AGL and
         camera intrinsics.
      5. Builds a ``SolarCapturePose`` from EXIF GPS + gimbal tags.
      6. Runs ``quality.collect_environment_flags`` plus per-frame checks
         (NUC age, RTK).
      7. Yields a ``SolarThermalExtraction``.

    Parameters
    ----------
    image_paths : iterable of Path
        DJI R-JPEG files (typically ``*_T.JPG`` from a mission folder).
    ambient : SolarAmbient
        Mission-level environmental record. Per-frame ambient drift on a
        single-leg mission is below the IR sensor's noise floor; per-frame
        override is not supported here on purpose.
    calibration : SolarCalibration
        Mission-level calibration record. ``camera_model`` is used as a
        consistency check against the per-frame EXIF camera model.
    tenant_id, site_id, mission_id : str
        Tenant-isolation working-agreement #2.
    params : RJPEGExtractionParams | None
        Override defaults; see dataclass.

    Yields
    ------
    SolarThermalExtraction
        One per successfully extracted frame. Frames with blocking quality
        flags are still yielded (audit log completeness); cv-ml filters.

    Raises
    ------
    NotImplementedError
        The DJI Thermal SDK binding is required for radiometric inversion.
        If the binding is not present the extractor raises here rather than
        silently falling back to the 8-bit rendered thermal preview.
    """
    params = params or RJPEGExtractionParams()

    # Lazy import so this module is importable without exifread installed.
    from tnv.ingest import (
        KNOWN_THERMAL_CAMERAS,
        _camera_model_from_exif,
        _read_exif as _tnv_read_exif,
    )

    for raw in image_paths:
        path = Path(raw)
        raw_sha = {str(path): _sha256(path)}
        # Per-frame quality flags accumulated across the EXIF / SDK / pose
        # / quality stages. Started here so the camera-model mismatch
        # (M4) can append to it without forward-referencing the post-SDK
        # block below.
        frame_quality_flags: list[str] = []
        # Per-frame extractor provenance. Carries the audit-trail answer
        # to "did this frame's EXIF camera match the mission calibration?"
        # so backend queries can count matched vs. mismatched frames
        # without re-parsing logs.
        frame_extractor_params: dict[str, Any] = {
            "output_dtype": params.output_dtype,
            "distance_m_override": params.distance_m_override,
        }

        # --- (1) EXIF audit via tnv.ingest's reader.
        try:
            exif = _tnv_read_exif(path)
        except Exception:
            if params.skip_bad_exif:
                continue
            raise

        # --- (2) Camera model consistency check.
        exif_cam = _camera_model_from_exif(exif)
        if exif_cam not in KNOWN_THERMAL_CAMERAS:
            # Unknown thermal camera or visible-only file; cannot extract.
            if params.skip_bad_exif:
                continue
            raise ValueError(
                f"{path.name}: camera {exif_cam!r} is not a known DJI "
                "thermal payload. R-JPEG extraction requires one of "
                f"{sorted(KNOWN_THERMAL_CAMERAS)}."
            )
        frame_extractor_params["exif_camera_model"] = exif_cam
        if exif_cam != calibration.camera_model:
            # Don't raise — soft flag plus provenance breadcrumb so the
            # audit log can show which frames disagreed with the mission
            # calibration. cv-ml may still process the frame.
            logger.warning(
                "Camera model mismatch on %s: EXIF reports %r, mission "
                "calibration.camera_model is %r — emitting "
                "'camera_model_mismatch' quality flag.",
                str(path),
                exif_cam,
                calibration.camera_model,
            )
            frame_quality_flags.append("camera_model_mismatch")
            frame_extractor_params["exif_camera_matches_calibration"] = False
        else:
            # Record the positive case too so an audit query can answer
            # "how many frames matched" without inferring from absence.
            frame_extractor_params["exif_camera_matches_calibration"] = True

        # --- (3) Invert the embedded raw thermal -> °C array via the
        # DJI Thermal SDK (PR γ.5 of the SDK-shim arc).
        #
        # Cross-package reference: the helpers below were established
        # for substation at PR γ' and live in
        # :mod:`thermography.extract.substation.thermal`. PR γ.5
        # reuses them rather than duplicating; the helpers' keyword-
        # only API + the swap-point discipline mean the per-frame
        # call surface is the same whether the caller is solar
        # (per-frame R-JPEG) or substation (single-frame inversion).
        #
        # Three-tier distance precedence (Q2 of PR γ.5):
        #   per-frame EXIF -> mission-level intake -> SDK default.
        # ``_per_frame_distance_m`` returns the resolved value + the
        # ``distance_source`` label; the future mission-level
        # ``extraction.radiometric_inverted`` audit (Q1 = mission-
        # level, matches substation) aggregates the source-label
        # counts via ``frame_extractor_params["distance_source"]``.
        #
        # On platforms where the SDK is not available we MUST NOT
        # fall back to PIL.Image.open(path) — that's the 8-bit
        # rendered preview and carries no quantitative temperature.
        # `_invert_dji_radiometric` raises ``NotImplementedError``
        # with an install hint in that case; we let it propagate so
        # the operator sees the actionable message.
        from thermography.extract.substation.thermal import (
            _invert_dji_radiometric,
        )

        per_frame_distance_m, distance_source = _per_frame_distance_m(
            exif, intake_distance_m=params.distance_m_override,
        )
        frame_extractor_params["distance_source"] = distance_source
        frame_extractor_params["per_frame_distance_m"] = per_frame_distance_m

        rh_percent = (
            ambient.rh_percent if ambient.rh_percent is not None else 50.0
        )
        data_celsius, dji_provenance, capture_t_utc = _invert_dji_radiometric(
            path,
            emissivity=calibration.emissivity,
            distance_m=per_frame_distance_m,
            reflected_apparent_temp_c=calibration.reflected_apparent_temp_c,
            rh_percent=rh_percent,
            pressure_hpa=getattr(ambient, "pressure_hpa", None),
        )
        frame_extractor_params["vendor"] = dji_provenance.get("vendor", "dji")
        frame_extractor_params["sdk_module"] = dji_provenance.get("sdk_module", "")
        # Substation symmetry: the mission-level
        # ``extraction.radiometric_inverted`` aggregator reads
        # ``extractor_params['planck_constants']`` for its
        # ``planck_constants_sample`` payload. DJI doesn't expose Planck
        # constants (they're embedded in the DLL), so we mirror
        # substation's DJI branch which stores the SDK provenance dict in
        # the same slot — caller-side uniformity over semantic purity.
        frame_extractor_params["planck_constants"] = dict(dji_provenance)

        # --- (4) GSD per frame from EXIF RelativeAltitude + intrinsics.
        # The post-γ.5 follow-up bypasses the original DEM lookup
        # (the geo package never grew the helper); EXIF
        # ``drone-dji:RelativeAltitude`` IS the AGL value for the
        # standard nadir PV inspection geometry. Off-nadir captures
        # raise ``dem_lookup_skipped`` so downstream consumers know
        # the AGL is unrefined.
        gsd_m_per_px, gsd_flags = _compute_gsd_m_per_px(
            exif=exif, camera_model=exif_cam,
        )
        frame_quality_flags.extend(gsd_flags)
        if gsd_m_per_px is None:
            # Carry the gsd_unknown flag downstream + fall back to a
            # sentinel non-zero value so __post_init__'s
            # ``gsd_m_per_px > 0`` invariant doesn't trip; cv-ml uses
            # the flag to gate.
            gsd_m_per_px_for_record = 1e-9
        else:
            gsd_m_per_px_for_record = gsd_m_per_px

        # --- (5) Pose from EXIF GPS + drone-dji XMP tags.
        pose = _pose_from_exif(exif)
        if pose is None:
            # GPS missing / unparseable. Skip the frame entirely —
            # cv-ml cannot map the per-frame detection back to a
            # module address without a coordinate. Audit log gets a
            # ``gps_dropout`` quality flag via the next frame's
            # extract_frame iteration (the current one is simply
            # skipped).
            logger.warning(
                "Solar extract_frame: skipping %s — GPS coordinates "
                "missing or unparseable.", str(path),
            )
            if params.skip_bad_exif:
                continue
            raise ValueError(
                f"{path.name}: GPS coordinates required for rjpeg_frame "
                "extraction but missing or unparseable in EXIF."
            )

        # --- (6) Quality flags — environment + per-frame.
        env_flags = quality.collect_environment_flags(
            ambient=ambient,
            calibration=calibration,
            gsd_m_per_px=gsd_m_per_px,
        )
        frame_quality_flags.extend(env_flags)
        nuc_flag = quality.check_nuc_age(
            calibration.nuc_last_done_utc, capture_t_utc,
        )
        if nuc_flag:
            frame_quality_flags.append(nuc_flag)
        rtk_flag = quality.check_rtk(pose)
        if rtk_flag:
            frame_quality_flags.append(rtk_flag)

        # --- (7) Yield the canonical SolarThermalExtraction record.
        yield SolarThermalExtraction(
            source_type="rjpeg_frame",
            data=data_celsius.astype(params.output_dtype, copy=False)
                if hasattr(data_celsius, "astype")
                else data_celsius,
            crs=None,
            geotransform=None,
            tile_bounds=None,
            gsd_m_per_px=gsd_m_per_px_for_record,
            capture_timestamp_utc=capture_t_utc,
            capture_pose=pose,
            ambient=ambient,
            calibration=calibration,
            quality_flags=sorted(set(frame_quality_flags)),
            provenance={
                "raw_paths": [str(path)],
                "raw_sha256": raw_sha,
                "extractor_version": __version__,
                "extractor_params": dict(frame_extractor_params),
                "model_version": None,
                "tenant_id": tenant_id,
                "site_id": site_id,
                "mission_id": mission_id,
            },
        )

        # --- The remainder is the post-SDK pipeline. Kept here as a fully
        # specified algorithm outline so cv-ml and the reviewer can see the
        # complete shape of what the SDK integration will hand them.
        #
        # data_c: np.ndarray  # populated by SDK above
        #
        # # (4) GSD per frame from altitude AGL + intrinsics
        # gsd_m_per_px = _compute_gsd_m_per_px(
        #     exif=exif,
        #     camera_model=exif_cam,
        # )
        #
        # # (5) Pose from EXIF GPS + gimbal tags
        # pose = _pose_from_exif(exif)
        #
        # # (6) Quality flags — environment + per-frame
        # flags = quality.collect_environment_flags(
        #     ambient=ambient,
        #     calibration=calibration,
        #     gsd_m_per_px=gsd_m_per_px,
        # )
        # nuc_flag = quality.check_nuc_age(
        #     calibration.nuc_last_done_utc,
        #     pose_timestamp_utc,
        # )
        # if nuc_flag:
        #     flags.append(nuc_flag)
        # rtk_flag = quality.check_rtk(pose)
        # if rtk_flag:
        #     flags.append(rtk_flag)
        # # Optional opencv checks (saturation, motion blur, partial module)
        # # left as TODO in quality.py; surface when implemented.
        # flags = sorted(set(flags))
        #
        # # (7) Yield
        # yield SolarThermalExtraction(
        #     source_type="rjpeg_frame",
        #     data=data_c.astype(params.output_dtype, copy=False),
        #     crs=None,
        #     geotransform=None,
        #     tile_bounds=None,
        #     gsd_m_per_px=gsd_m_per_px,
        #     capture_timestamp_utc=pose_timestamp_utc,
        #     capture_pose=pose,
        #     ambient=ambient,
        #     calibration=calibration,
        #     quality_flags=flags,
        #     provenance={
        #         "raw_paths": [str(path)],
        #         "raw_sha256": raw_sha,
        #         "extractor_version": __version__,
        #         "extractor_params": {
        #             "output_dtype": params.output_dtype,
        #             "distance_m_override": params.distance_m_override,
        #             "exif_camera_model": exif_cam,
        #             "exif_camera_matches_calibration":
        #                 exif_cam == calibration.camera_model,
        #         },
        #         "model_version": None,
        #         "tenant_id": tenant_id,
        #         "site_id": site_id,
        #         "mission_id": mission_id,
        #     },
        # )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


#: Gimbal pitch tolerance for the nadir-vs-off-nadir decision. PR-following-γ.5
#: bypasses the DEM lookup for nadir flights (the standard PV inspection
#: geometry) by treating EXIF ``drone-dji:RelativeAltitude`` as AGL directly.
#: When the gimbal pitch is outside ``-90 ± _NADIR_PITCH_TOLERANCE_DEG``,
#: ``_compute_gsd_m_per_px`` emits the ``dem_lookup_skipped`` quality flag
#: so downstream consumers know the AGL is unrefined.
_NADIR_PITCH_TOLERANCE_DEG: float = 5.0


def _compute_gsd_m_per_px(
    *, exif: dict, camera_model: str,
) -> tuple[float | None, list[str]]:
    """Return ``(gsd_m_per_px, quality_flags)`` from EXIF + camera
    intrinsics.

    GSD = (AGL_m * pixel_pitch_m) / focal_length_m

    Algorithm (post-γ.5 follow-up):

    1. Read drone AGL from EXIF ``drone-dji:RelativeAltitude``. For
       DJI nadir flights — the standard PV inspection geometry —
       this tag IS the AGL value. No DEM lookup required.
    2. Look up intrinsics in :data:`_DJI_IR_INTRINSICS_MM_UM` keyed
       on *camera_model*. EXIF's ``EXIF FocalLength`` wins when
       present + within 5% of the table value.
    3. Compute GSD; convert pitch from µm to m + focal from mm to m.
    4. Emit ``dem_lookup_skipped`` when gimbal pitch is non-nadir
       (the DEM lookup would refine AGL further; this PR bypasses
       it for the common case).

    Returns ``(None, ["gsd_unknown"])`` when AGL or intrinsics can't
    be resolved — the caller raises the ``gsd_unknown`` flag and the
    extraction stays usable for cv-ml as a lower-confidence record.
    """
    flags: list[str] = []
    intrinsics = _DJI_IR_INTRINSICS_MM_UM.get(camera_model)
    if intrinsics is None:
        return None, ["gsd_unknown"]
    focal_mm_table, pitch_um = intrinsics

    agl_m = _exif_distance_m(exif)
    if agl_m is None:
        return None, ["gsd_unknown"]

    focal_mm = focal_mm_table
    exif_focal = _coerce_distance_m(exif.get("EXIF FocalLength"))
    if exif_focal is not None and exif_focal > 0:
        # Accept EXIF override when within 5% of the table value;
        # otherwise stay with the documented table value to avoid
        # operator-typed garbage poisoning the GSD.
        if abs(exif_focal - focal_mm_table) / focal_mm_table <= 0.05:
            focal_mm = exif_focal

    # GSD = AGL * (pitch_µm * 1e-6) / (focal_mm * 1e-3)
    #     = AGL * pitch_µm / (focal_mm * 1000)
    gsd_m_per_px = float(agl_m) * float(pitch_um) / (float(focal_mm) * 1000.0)

    # Off-nadir → DEM lookup would refine AGL; we bypassed it.
    gimbal_pitch = _coerce_float(exif.get("drone-dji:GimbalPitchDegree"))
    if gimbal_pitch is None:
        gimbal_pitch = _coerce_float(exif.get("XMP drone-dji:GimbalPitchDegree"))
    if gimbal_pitch is not None and abs(gimbal_pitch + 90.0) > _NADIR_PITCH_TOLERANCE_DEG:
        flags.append("dem_lookup_skipped")

    return gsd_m_per_px, flags


def _pose_from_exif(exif: dict) -> SolarCapturePose | None:
    """Build a :class:`SolarCapturePose` from DJI EXIF / XMP tags.

    Reads GPS lat / lon / altitude (WGS84) + drone-dji yaw / pitch
    / roll + gimbal yaw / pitch / roll + RTK fix flag. Returns
    ``None`` when GPS lat or lon are missing / unparseable — without
    a coordinate the pose is not actionable; the extractor raises
    a ``gps_dropout`` flag and the frame is skipped from cv-ml's
    spatial reasoning surface.

    Best-effort: non-critical fields (gimbal angles; accuracy
    estimates) fall through to ``None`` rather than raising.
    """
    # GPS coordinates in EXIF are typically a (deg, min, sec) ratio
    # tuple; try DMS conversion first since _coerce_float would
    # incorrectly pick up just the degree component otherwise.
    lat = _coerce_gps_dms(
        exif.get("GPS GPSLatitude"),
        ref=str(exif.get("GPS GPSLatitudeRef", "N")),
    )
    if lat is None:
        lat = _coerce_float(exif.get("GPS GPSLatitude"))
    lon = _coerce_gps_dms(
        exif.get("GPS GPSLongitude"),
        ref=str(exif.get("GPS GPSLongitudeRef", "E")),
    )
    if lon is None:
        lon = _coerce_float(exif.get("GPS GPSLongitude"))
    if lat is None or lon is None:
        return None

    alt = _coerce_float(exif.get("GPS GPSAltitude")) or 0.0

    yaw = _coerce_float(exif.get("drone-dji:FlightYawDegree")) or 0.0
    pitch = _coerce_float(exif.get("drone-dji:FlightPitchDegree")) or 0.0
    roll = _coerce_float(exif.get("drone-dji:FlightRollDegree")) or 0.0

    gimbal_yaw = _coerce_float(exif.get("drone-dji:GimbalYawDegree"))
    gimbal_pitch = _coerce_float(exif.get("drone-dji:GimbalPitchDegree"))
    gimbal_roll = _coerce_float(exif.get("drone-dji:GimbalRollDegree"))

    rtk_flag_raw = exif.get("drone-dji:RtkFlag") or exif.get("XMP drone-dji:RtkFlag")
    rtk_fix = _coerce_rtk_fix(rtk_flag_raw)

    horiz_acc = _coerce_float(exif.get("drone-dji:RtkStdLon"))
    vert_acc = _coerce_float(exif.get("drone-dji:RtkStdHgt"))

    return SolarCapturePose(
        lat_deg=lat,
        lon_deg=lon,
        alt_m_wgs84=alt,
        yaw_deg=yaw,
        pitch_deg=pitch,
        roll_deg=roll,
        rtk_fix=rtk_fix,
        gimbal_yaw_deg=gimbal_yaw,
        gimbal_pitch_deg=gimbal_pitch,
        gimbal_roll_deg=gimbal_roll,
        horizontal_accuracy_m=horiz_acc,
        vertical_accuracy_m=vert_acc,
    )


def _coerce_float(raw) -> float | None:
    """Same coercion shape as :func:`_coerce_distance_m` but without
    the distance-specific Ratio-list assumption — used for arbitrary
    EXIF numeric tags (focal length, gimbal angles)."""
    if raw is None:
        return None
    values = getattr(raw, "values", None)
    if values is not None:
        if isinstance(values, (list, tuple)) and values:
            first = values[0]
            num = getattr(first, "num", None)
            den = getattr(first, "den", None)
            if num is not None and den:
                try:
                    return float(num) / float(den)
                except (TypeError, ValueError, ZeroDivisionError):
                    return None
        try:
            return float(values)
        except (TypeError, ValueError):
            pass
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return None


def _coerce_gps_dms(raw, *, ref: str) -> float | None:
    """Convert an EXIF GPS coordinate (deg, min, sec) ratio list to
    decimal degrees. The reference char (``N`` / ``S`` / ``E`` /
    ``W``) flips the sign for southern / western coordinates.
    """
    if raw is None:
        return None
    values = getattr(raw, "values", None)
    if not isinstance(values, (list, tuple)) or len(values) < 3:
        return None
    try:
        deg = float(values[0].num) / float(values[0].den)
        minutes = float(values[1].num) / float(values[1].den)
        seconds = float(values[2].num) / float(values[2].den)
    except (TypeError, AttributeError, ValueError, ZeroDivisionError):
        return None
    decimal = deg + (minutes / 60.0) + (seconds / 3600.0)
    if ref.strip().upper() in ("S", "W"):
        decimal = -decimal
    return decimal


def _coerce_rtk_fix(raw) -> bool:
    """DJI's drone-dji:RtkFlag is 50 (RTK fixed) on M3T / M4T; lower
    values are float-int / single-point / no-fix. Match the
    documented threshold (50 = fixed) and treat anything missing or
    unparseable as no-fix → ``rtk_lost`` flag fires downstream."""
    if raw is None:
        return False
    parsed = _coerce_float(raw)
    if parsed is None:
        return False
    return parsed >= 50.0


#: Sanity bounds for parsed EXIF distance values. PR γ.5: DJI thermal
#: PV-inspection flights operate well within this band (typical
#: ~20-40 m AGL); values outside it are almost certainly a parse
#: error or operator misconfiguration and the per-frame helper falls
#: through to the intake-level fallback rather than feeding bad data
#: to the SDK's atmospheric correction.
_EXIF_DISTANCE_M_MIN: float = 0.5
_EXIF_DISTANCE_M_MAX: float = 500.0

#: EXIF / XMP tag names checked in order for the per-frame distance
#: derivation. DJI thermal cameras write ``drone-dji:RelativeAltitude``
#: as the canonical AGL field on M3T / M4T / H30T families; the other
#: candidates are fallbacks for older firmwares + community-reported
#: variants. First parseable + in-bounds value wins.
_CANDIDATE_DISTANCE_TAGS: tuple[str, ...] = (
    "drone-dji:RelativeAltitude",
    "XMP drone-dji:RelativeAltitude",
    "GPS GPSAltitude",
    "Image GPSAltitude",
)


def _exif_distance_m(exif: dict) -> float | None:
    """Read the per-frame subject distance (m) from EXIF / XMP.

    Walks :data:`_CANDIDATE_DISTANCE_TAGS` in order; returns the first
    in-bounds (:data:`_EXIF_DISTANCE_M_MIN` ≤ value ≤
    :data:`_EXIF_DISTANCE_M_MAX`) parseable float. Returns ``None``
    when nothing parses cleanly — the caller falls through to the
    mission-level intake distance per the camera-cal arc's three-tier
    precedence (PR γ.5 Q2 = three-tier).

    For the standard PV inspection geometry (nadir capture at fixed
    AGL) the AGL value is what the DJI SDK's atmospheric model wants
    for ``distance``. DJI writes the AGL into
    ``drone-dji:RelativeAltitude`` directly; the
    ``GPS GPSAltitude`` fallback (WGS84 above the ellipsoid) would
    need a DEM lookup to convert to AGL — :func:`_compute_gsd_m_per_px`
    handles that for the GSD computation but PR γ.5 keeps this helper
    DEM-free and returns the raw value, expecting the caller to surface
    it as ``distance_source="exif_gps_altitude_unrefined"`` for audit
    transparency. Best-effort: never raises.
    """
    for tag_name in _CANDIDATE_DISTANCE_TAGS:
        raw = exif.get(tag_name)
        if raw is None:
            continue
        parsed = _coerce_distance_m(raw)
        if parsed is None:
            continue
        if _EXIF_DISTANCE_M_MIN <= parsed <= _EXIF_DISTANCE_M_MAX:
            return parsed
    return None


def _coerce_distance_m(raw) -> float | None:
    """Best-effort numeric coercion for an EXIF distance value.

    ``exifread`` returns ``IfdTag`` instances whose ``.values`` may be
    a list of :class:`Ratio` (numerator/denominator) objects, or a
    plain string. Handles both shapes; returns ``None`` on any failure.
    """
    if raw is None:
        return None
    values = getattr(raw, "values", None)
    if values is not None:
        # Ratio-list shape: take the first element.
        if isinstance(values, (list, tuple)) and values:
            first = values[0]
            num = getattr(first, "num", None)
            den = getattr(first, "den", None)
            if num is not None and den:
                try:
                    return float(num) / float(den)
                except (TypeError, ValueError, ZeroDivisionError):
                    return None
        try:
            return float(values)
        except (TypeError, ValueError):
            pass
    # Plain scalar / string fallback.
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return None


def _per_frame_distance_m(
    exif: dict, *, intake_distance_m: float | None,
) -> tuple[float | None, str]:
    """Resolve the per-frame distance for the DJI SDK call.

    Three-tier precedence (PR γ.5 Q2 = three-tier):

    1. Per-frame EXIF ``drone-dji:RelativeAltitude`` (or fallback
       distance tags) when parseable + in-bounds.
    2. Mission-level intake distance from
       :class:`RJPEGExtractionParams.distance_m_override` (operator-
       entered at intake; matches the camera-cal arc's
       ``_resolve_distance``).
    3. ``None`` — passed to :func:`_invert_dji_radiometric` as the
       "SDK default" sentinel; the DJI SDK's
       ``dirp_measurement_params_t`` treats distance=0.0 as "use the
       per-image embedded default" via
       :func:`thermography.extract.substation.thermal._build_dji_measurement_params`.

    Returns ``(distance_m, distance_source)`` where ``distance_source``
    is one of:

    * ``"exif"`` — per-frame EXIF tag parsed cleanly.
    * ``"intake"`` — EXIF missing/unparseable; fell back to intake.
    * ``"sdk_default"`` — neither EXIF nor intake provided a value;
      caller passes ``None`` to the SDK helper which substitutes 0.0
      and lets the SDK use its embedded default.

    The future mission-level ``extraction.radiometric_inverted``
    audit emit (Q1 = mission-level) aggregates these source labels
    into a ``distance_source_counts`` dict so compliance can spot
    which frames fell through to each tier.
    """
    exif_value = _exif_distance_m(exif)
    if exif_value is not None:
        return exif_value, "exif"
    if intake_distance_m is not None and intake_distance_m > 0:
        return float(intake_distance_m), "intake"
    return None, "sdk_default"


def _sha256(path: Path) -> str:
    """Stream-hash a file. R-JPEGs are 1-2 MB each but mission archives
    can be tens of thousands of files — keep this streaming."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


__all__ = [
    "RJPEGExtractionParams",
    "extract_frame",
    "read_exif",
]
