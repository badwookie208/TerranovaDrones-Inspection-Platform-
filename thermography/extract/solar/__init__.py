"""
Solar PV thermal radiometric extraction package.

Public API
----------
Everything ``cv-ml`` needs is re-exported here. cv-ml should import from
``thermography.extract.solar`` (this module) or
``thermography.extract.solar.contract`` for typing — not from the
source-specific submodules (``rjpeg``, ``ortho``).

Two source paths, one contract:

- :func:`extract_rjpeg` — per-frame DJI R-JPEG inversion via the DJI Thermal
  SDK. One ``SolarThermalExtraction`` per image. CRS is None.
- :func:`extract_ortho` — wraps a validated radiometric ortho (gated by
  ``tnv.validate.validate_ortho``) and yields 1024 x 1024 tiles with 64 px
  overlap. CRS and geotransform populated.

Example
-------
>>> from thermography.extract.solar import (
...     extract_ortho,
...     SolarThermalExtraction,
    normalised_gsd_calibration,
...     BLOCKING_FLAGS,
... )
>>> for tile in extract_ortho(
...     ortho_path=...,
...     ambient=...,
...     calibration=...,
...     tenant_id="acme-utility",
...     site_id="permian-east-2",
...     mission_id="2026-05-18-thermal",
... ):
...     if tile.has_blocking_quality_issue():
...         continue
...     # hand `tile` to cv-ml panel-fault detector

This module is the BRIDGE / canonicalisation layer. It deliberately does not
reimplement EXIF audit (delegates to ``tnv.ingest``) or ortho validation
(delegates to ``tnv.validate``). It also does not classify severity — that
is downstream in ``tnv.classify`` after cv-ml returns detections.
"""
from __future__ import annotations

# Contract types — the stable surface for cv-ml.
from .contract import (
    IEC_MAX_WIND_M_S,
    IEC_MIN_IRRADIANCE_W_PER_M2,
    IEC_TS_62446_3_MAX_GSD_M_PER_PX,
    SolarAmbient,
    SolarCalibration,
    SolarCapturePose,
    SolarThermalExtraction,
    normalised_gsd_calibration,
    SourceType,
)

# Source-specific entrypoints. Keep these aliased names stable.
from .ortho import (
    DEFAULT_TILE_OVERLAP,
    DEFAULT_TILE_SIZE,
    OrthoExtractionParams,
    OrthoValidationError,
    extract_tiles as extract_ortho,
)
from .rjpeg import (
    RJPEGExtractionParams,
    extract_frame as extract_rjpeg,
    read_exif,
)

# Quality flag enum + blocking-set; cv-ml may want both for review-UI badges.
from .quality import (
    ABSOLUTE_TEMPERATURE_UNCERTAINTY_K,
    BLOCKING_FLAGS,
    QUALITY_FLAGS,
    collect_environment_flags,
    scene_temperature_stats,
)


__version__ = "0.1.0"

__all__ = [
    # Contract
    "SolarThermalExtraction",
    "normalised_gsd_calibration",
    "SourceType",
    "SolarCapturePose",
    "SolarAmbient",
    "SolarCalibration",
    # IEC thresholds (downstream pulls these from here)
    "IEC_MIN_IRRADIANCE_W_PER_M2",
    "IEC_MAX_WIND_M_S",
    "IEC_TS_62446_3_MAX_GSD_M_PER_PX",
    # Extractors
    "extract_rjpeg",
    "extract_ortho",
    # Absolute-temperature evidence (retained per frame, see tnv.detect) and
    # what one of those numbers is actually worth.
    "scene_temperature_stats",
    "ABSOLUTE_TEMPERATURE_UNCERTAINTY_K",
    # Param objects + errors
    "RJPEGExtractionParams",
    "OrthoExtractionParams",
    "OrthoValidationError",
    "DEFAULT_TILE_SIZE",
    "DEFAULT_TILE_OVERLAP",
    # Quality
    "QUALITY_FLAGS",
    "BLOCKING_FLAGS",
    "collect_environment_flags",
    # Convenience re-exports from tnv.ingest
    "read_exif",
    # Version
    "__version__",
]
