"""
Substation radiometric / multi-modality extraction package.

Public API
----------
Everything cv-ml needs is re-exported here. cv-ml should import from
``thermography.extract.substation`` (this module) or from
``...substation.contract`` for typing — not from the modality-specific
submodules.

Example
-------
>>> from thermography.extract.substation import (
...     extract_thermal_frame, SubstationExtraction, SUBSTATION_EMISSIVITY,
... )
>>> for frame in extract_thermal_frame(image_path=..., telemetry_path=..., ...):
...     if frame.has_blocking_quality_issue():
...         continue
...     # hand `frame` to cv-ml detector
"""
from __future__ import annotations

# Contract types — the stable surface for cv-ml.
from .contract import (
    ALLOWED_UNITS,
    Modality,
    NercCipClassification,
    SubstationAmbient,
    SubstationCapturePose,
    SubstationExtraction,
    SubstationLoadContext,
)

# Modality-specific entrypoints. Keep these names stable.
from .thermal import (
    ThermalExtractionParams,
    extract_thermal_frame,
    extract_thermal_ortho,
)
from .uv_corona import (
    UVCoronaExtractionParams,
    extract_uv_frame,
)
from .visual_rgb import (
    VisualRGBExtractionParams,
    extract_rgb_frame,
)

# Quality flag enum + blocking-set; cv-ml uses both for review-UI badges.
from .quality import (
    ASTM_E1934_SOLAR_REFLECTION_CHECK_REQUIRED,
    BLOCKING_FLAGS,
    ISO_18434_MAX_WIND_M_S,
    NETA_LOAD_REFERENCE_PERCENT,
    QUALITY_FLAGS,
)

# Emissivity table + unreliable-material gate.
from .emissivity import (
    DEFAULT_UNIFORM_EMISSIVITY,
    EMISSIVITY_UNRELIABLE_THRESHOLD,
    SUBSTATION_EMISSIVITY,
    UNRELIABLE_MATERIALS,
)


__version__ = "0.1.0"


__all__ = [
    # Contract
    "SubstationExtraction",
    "SubstationCapturePose",
    "SubstationAmbient",
    "SubstationLoadContext",
    "Modality",
    "NercCipClassification",
    "ALLOWED_UNITS",
    # Extractors
    "extract_thermal_frame",
    "extract_thermal_ortho",
    "extract_uv_frame",
    "extract_rgb_frame",
    # Param objects
    "ThermalExtractionParams",
    "UVCoronaExtractionParams",
    "VisualRGBExtractionParams",
    # Quality
    "QUALITY_FLAGS",
    "BLOCKING_FLAGS",
    "NETA_LOAD_REFERENCE_PERCENT",
    "ISO_18434_MAX_WIND_M_S",
    "ASTM_E1934_SOLAR_REFLECTION_CHECK_REQUIRED",
    # Emissivity
    "SUBSTATION_EMISSIVITY",
    "UNRELIABLE_MATERIALS",
    "EMISSIVITY_UNRELIABLE_THRESHOLD",
    "DEFAULT_UNIFORM_EMISSIVITY",
    # Version
    "__version__",
]
