"""
Agriculture radiometric / spectral extraction package.

Public API
----------
Everything cv-ml needs is re-exported here. cv-ml should import from
``thermography.extract.agriculture`` (this module) or from
``...agriculture.contract`` for typing — not from the modality-specific
submodules.

Example
-------
>>> from thermography.extract.agriculture import (
...     extract_multispectral_ortho, AgricultureExtraction, compute_standard_vis,
... )
>>> for tile in extract_multispectral_ortho(ortho_path=..., ...):
...     if tile.has_blocking_quality_issue():
...         continue
...     # hand `tile` to cv-ml agronomic classifier

Modality dispatch
-----------------
- multispectral  -> extract_multispectral_ortho, extract_multispectral_frame
- hyperspectral  -> extract_hyperspectral_cube
- rgb            -> extract_rgb_ortho
"""
from __future__ import annotations

# Contract types — the stable surface for cv-ml.
from .contract import (
    ALLOWED_UNITS,
    AgAmbient,
    AgCapturePose,
    AgFieldContext,
    AgricultureExtraction,
    CropType,
    DataClassification,
    IrrigationType,
    KNOWN_VEGETATION_INDICES,
    MULTISPECTRAL_CANONICAL_BANDS,
    Modality,
)

# Modality-specific entrypoints.
from .multispectral import (
    CAMERA_BAND_ORDER,
    MultispectralExtractionParams,
    extract_multispectral_frame,
    extract_multispectral_ortho,
)
from .hyperspectral import (
    BROADBAND_SYNTHESIS_CENTRES_NM,
    HyperspectralExtractionParams,
    extract_hyperspectral_cube,
)
from .rgb import (
    RGBExtractionParams,
    extract_rgb_ortho,
)

# Quality flag enum + blocking-set + thresholds.
from .quality import (
    BLOCKING_FLAGS,
    DLS_VARIANCE_THRESHOLD_PERCENT,
    GSD_MAX_INDEX_BLOCK_M_PER_PX,
    GSD_MAX_PLANT_COUNT_M_PER_PX,
    PANEL_REFLECTANCE_STALE_SECONDS,
    QUALITY_FLAGS,
    SOLAR_ELEVATION_MIN_DEG,
    WIND_MAX_M_PER_S,
)

# Vegetation index helpers — real implementations.
from .vi import (
    INDEX_REQUIRED_BANDS,
    compute_standard_vis,
    gndvi,
    mcari,
    ndre,
    ndvi,
    savi,
)


__version__ = "0.1.0"


__all__ = [
    # Contract
    "AgricultureExtraction",
    "AgCapturePose",
    "AgAmbient",
    "AgFieldContext",
    "Modality",
    "CropType",
    "IrrigationType",
    "DataClassification",
    "ALLOWED_UNITS",
    "MULTISPECTRAL_CANONICAL_BANDS",
    "KNOWN_VEGETATION_INDICES",
    # Extractors
    "extract_multispectral_ortho",
    "extract_multispectral_frame",
    "extract_hyperspectral_cube",
    "extract_rgb_ortho",
    # Param objects
    "MultispectralExtractionParams",
    "HyperspectralExtractionParams",
    "RGBExtractionParams",
    "CAMERA_BAND_ORDER",
    "BROADBAND_SYNTHESIS_CENTRES_NM",
    # Quality
    "QUALITY_FLAGS",
    "BLOCKING_FLAGS",
    "SOLAR_ELEVATION_MIN_DEG",
    "WIND_MAX_M_PER_S",
    "GSD_MAX_PLANT_COUNT_M_PER_PX",
    "GSD_MAX_INDEX_BLOCK_M_PER_PX",
    "PANEL_REFLECTANCE_STALE_SECONDS",
    "DLS_VARIANCE_THRESHOLD_PERCENT",
    # Vegetation indices
    "ndvi",
    "ndre",
    "gndvi",
    "savi",
    "mcari",
    "compute_standard_vis",
    "INDEX_REQUIRED_BANDS",
    # Version
    "__version__",
]
