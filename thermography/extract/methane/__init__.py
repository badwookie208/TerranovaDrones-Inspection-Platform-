"""
Methane radiometric extraction package.

Public API
----------
Everything cv-ml needs is re-exported here. cv-ml should import from
``thermography.extract.methane`` (this module) or from ``...methane.contract``
for typing — not from the sensor-specific submodules.

Example
-------
>>> from thermography.extract.methane import extract_ogi, MethaneExtraction
>>> for frame in extract_ogi(video_path=..., telemetry_path=..., ...):
...     if frame.has_blocking_quality_issue():
...         continue
...     # hand `frame` to cv-ml detector
"""
from __future__ import annotations

# Contract types — the stable surface for cv-ml.
from .contract import (
    ALLOWED_UNITS,
    CapturePose,
    MethaneExtraction,
    SensorType,
    WindVector,
)

# Sensor-specific entrypoints. Keep these names stable.
from .ogi import OGIExtractionParams, extract_video as extract_ogi
from .tdlas import TDLASExtractionParams, extract_survey as extract_tdlas
from .hyperspectral import (
    HyperspectralExtractionParams,
    RetrievalMethod,
    extract_swath as extract_hyperspectral,
)

# Quality flag enum + blocking-set; cv-ml may want both for review-UI badges.
from .quality import BLOCKING_FLAGS, QUALITY_FLAGS


__version__ = "0.1.0"

__all__ = [
    # Contract
    "MethaneExtraction",
    "SensorType",
    "ALLOWED_UNITS",
    "WindVector",
    "CapturePose",
    # Extractors
    "extract_ogi",
    "extract_tdlas",
    "extract_hyperspectral",
    # Param objects
    "OGIExtractionParams",
    "TDLASExtractionParams",
    "HyperspectralExtractionParams",
    "RetrievalMethod",
    # Quality
    "QUALITY_FLAGS",
    "BLOCKING_FLAGS",
    # Version
    "__version__",
]
