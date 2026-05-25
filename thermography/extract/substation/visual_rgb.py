"""
Substation visual-RGB extraction.

Inputs
------
Visual-spectrum imagery from the DJI Zenmuse H30T optical / wide / zoom
cameras and the DJI P1 / mapping camera. Used for:

- **Vegetation encroachment** — clearance from energised conductors per
  the utility's vegetation-management policy (often FAC-003 derived).
- **Condition assessment** — visible oil leaks, broken porcelain, corrosion,
  bird-streak / nesting damage, cabinet door integrity.
- **Nameplate / label reading** — high-zoom captures of equipment plates
  for asset-management cross-check.
- **Second-angle confirmation** of suspect thermal hotspots on reflective
  hardware (the agent guide's "multi-angle capture for reflective surfaces"
  requirement).

Output
------
- ``modality = "visual_rgb"``
- ``data`` : (H, W, 3) uint8 sRGB JPEG bytes (most common case) OR
  (H, W, 3) float32 linearised RGB when the operator captured DNG / raw
  and asked for radiometric linearisation (``units = "linear"``).
- One ``SubstationExtraction`` per image.

Decisions baked into this module
--------------------------------
- **Default to uint8 sRGB.** Most substation visual work is documentary
  imagery, not photometry. The downstream uses (vegetation segmentation,
  nameplate OCR, condition classification) all operate on 8-bit sRGB.
- **Linear path is opt-in.** When the operator captured DNG / raw and we
  have a per-camera characterisation (gamma, colour primaries, white
  balance baseline), we can produce a radiometrically-linear RGB. This is
  needed for any quantitative work — e.g. comparing canopy colour against
  a reference for vegetation health.
- **EXIF read is non-vendor.** Unlike thermal and UV, ordinary RGB JPEGs
  can be read with the standard image stack (``imageio`` / ``Pillow``).
  Vendor SDKs are only required for DNG depending on camera model.
- **Zoom level is recorded.** The H30T's zoom camera has a wide focal-
  length range; the actual focal length matters for ground-sample-distance
  calculations and is recorded in calibration.

What this module does NOT do
----------------------------
- Vegetation classification (cv-ml owns).
- OCR / nameplate read (cv-ml owns).
- Condition-defect classification (cv-ml owns).
- Photogrammetric ortho production (``geo/pipelines/substation`` owns).
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Literal, Optional

try:  # pragma: no cover
    import numpy as np
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]

from .contract import (
    SubstationAmbient,
    SubstationCapturePose,
    SubstationExtraction,
    SubstationLoadContext,
)
from . import quality


__version__ = "0.1.0"

logger = logging.getLogger(__name__)


# ---- Tuning knobs --------------------------------------------------------

VRGBMode = Literal["uint8", "linear"]
DEFAULT_OUTPUT_MODE: VRGBMode = "uint8"


# ---- Public API ----------------------------------------------------------


@dataclass
class VisualRGBExtractionParams:
    """Operator-supplied params for one visual-RGB inspection's extraction."""

    output_mode: VRGBMode = DEFAULT_OUTPUT_MODE
    # If output_mode == "linear", the per-camera characterisation profile
    # to apply. None means linearisation cannot proceed and the extractor
    # should fall back to uint8 with a warning.
    camera_profile_id: Optional[str] = None


def extract_rgb_frame(
    *,
    image_path: str | Path,
    telemetry_path: str | Path,
    ambient: SubstationAmbient,
    load_context: SubstationLoadContext,
    calibration: dict,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    nerc_cip_classification: Literal["BCSI", "CEII", "public", "unknown"] = "unknown",
    params: Optional[VisualRGBExtractionParams] = None,
) -> Iterator[SubstationExtraction]:
    """Generator over visual-RGB captures.

    Yields one ``SubstationExtraction`` per image file (JPEG / DNG).

    Parameters
    ----------
    image_path : Path
        Path to a single image OR a directory containing the visual batch.
    telemetry_path : Path
        Time-synchronised telemetry.
    ambient : SubstationAmbient
        Environmental record. Solar irradiance feeds ``solar_glint``
        gating downstream.
    load_context : SubstationLoadContext
        Loading context — usually not directly meaningful for visual
        captures but recorded for consistency / audit.
    calibration : dict
        See ``SubstationExtraction.calibration``. Visual RGB requires
        ``focal_length_mm`` and ``zoom_level`` keys.
    tenant_id, site_id, mission_id : str
        Working-agreement #2 isolation IDs.
    nerc_cip_classification : Literal
        NERC CIP classification.
    params : VisualRGBExtractionParams | None
        Override defaults.

    Yields
    ------
    SubstationExtraction
        One per image.
    """
    params = params or VisualRGBExtractionParams()
    image_path = Path(image_path)
    telemetry_path = Path(telemetry_path)

    raw_sha256 = {
        str(image_path): _sha256(image_path) if image_path.is_file() else "directory",
        str(telemetry_path): _sha256(telemetry_path),
    }

    # Linear mode without a profile -> fall back to uint8 (M4 audit lesson:
    # warn and propagate; do not silently produce miscalibrated linear data).
    output_mode: VRGBMode = params.output_mode
    if output_mode == "linear" and not params.camera_profile_id:
        logger.warning(
            "output_mode='linear' requested but no camera_profile_id set; "
            "falling back to uint8"
        )
        output_mode = "uint8"

    # Algorithm outline:
    # 1. Iterate files. For each:
    #    a. Read EXIF for capture timestamp, focal length, zoom, GPS.
    #    b. Read pixels:
    #         uint8  -> imageio.imread (no vendor SDK needed)
    #         linear -> DNG via rawpy OR vendor SDK + per-camera profile
    #                   apply (gamma, primaries, WB).
    #    c. Interpolate telemetry to capture time.
    #    d. Run quality.collect_frame_flags.
    #    e. Yield SubstationExtraction.

    for image_file in _iter_visual_files(image_path):
        # --- Read pixels ---
        data, capture_t_utc = _read_visual_image(
            image_file, output_mode=output_mode,
            camera_profile_id=params.camera_profile_id,
        )

        # --- Pose at capture time ---
        pose = _pose_at(telemetry_path, capture_t_utc)

        # --- Quality flags ---
        flags = quality.collect_frame_flags(
            pose=pose,
            ambient=ambient,
            load_context=load_context,
            provenance={"nerc_cip_classification": nerc_cip_classification},
            modality="visual_rgb",
            raw_frame=data,
        )

        yield SubstationExtraction(
            modality="visual_rgb",
            data=data,
            units=output_mode,
            capture_timestamp_utc=capture_t_utc,
            capture_pose=pose,
            ambient=ambient,
            load_context=load_context,
            calibration=calibration,
            quality_flags=flags,
            provenance={
                "raw_paths": [str(image_file), str(telemetry_path)],
                "raw_sha256": raw_sha256,
                "extractor_version": __version__,
                "extractor_params": {
                    "output_mode": output_mode,
                    "camera_profile_id": params.camera_profile_id,
                },
                "model_version": None,
                "tenant_id": tenant_id,
                "site_id": site_id,
                "mission_id": mission_id,
                "nerc_cip_classification": nerc_cip_classification,
            },
        )


# ---- Internal helpers ----------------------------------------------------


def _iter_visual_files(path: Path) -> Iterator[Path]:
    """Yield visual-RGB image files from a path (file or directory)."""
    if path.is_file():
        yield path
        return
    for ext in (
        "*.jpg", "*.JPG", "*.jpeg", "*.JPEG",
        "*.dng", "*.DNG",
    ):
        yield from path.rglob(ext)


def _read_visual_image(
    image_file: Path,
    *,
    output_mode: VRGBMode,
    camera_profile_id: Optional[str],
) -> tuple[Any, datetime]:
    """Read a visual-RGB image and return ``(data, capture_t_utc)``.

    For ``output_mode="uint8"``: ``imageio.imread`` returns an (H, W, 3)
    uint8 array. No vendor SDK required — JPEGs from DJI cameras are
    standard sRGB.

    For ``output_mode="linear"``: read DNG with ``rawpy`` then apply the
    per-camera characterisation profile (gamma reversal + colour-matrix +
    white-balance baseline). The profile is looked up by
    ``camera_profile_id`` from a TBD camera-profile registry.
    """
    # TODO: implement
    #   import imageio.v3 as iio
    #   import exifread (or PIL.ExifTags)
    #   if output_mode == "uint8":
    #       data = iio.imread(image_file)
    #       capture_t_utc = _read_exif_datetime(image_file)
    #       return data, capture_t_utc
    #   else:  # linear
    #       import rawpy
    #       with rawpy.imread(str(image_file)) as raw:
    #           linear = raw.postprocess(...)
    #       linear_corrected = _apply_camera_profile(linear, camera_profile_id)
    #       ...
    raise NotImplementedError(
        "Visual-RGB read requires imageio + (for linear) rawpy + camera "
        "profile registry — not yet wired."
    )


def _pose_at(telemetry_path: Path, t_utc: datetime) -> SubstationCapturePose:
    """Interpolate telemetry to ``t_utc``."""
    # TODO: implement (shared helper across modalities; lift to utility).
    raise NotImplementedError(
        "Pose interpolation binding required (pandas + great-circle interp)."
    )


def _sha256(path: Path) -> str:
    """Stream-hash a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


__all__ = [
    "VisualRGBExtractionParams",
    "extract_rgb_frame",
    "VRGBMode",
]
