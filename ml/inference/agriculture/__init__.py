from __future__ import annotations

"""
Agriculture inference package (multispectral / hyperspectral / RGB).

Public entry points
-------------------
``detect(extraction) -> list[AgricultureDetection]``
    Orchestrator that runs the agriculture heads on a single
    ``AgricultureExtraction`` from ``thermography.extract.agriculture``.

``AgricultureDetection``
    Rich downstream-locked record. Carries tenant/site/mission/
    model_version/data_classification + extraction_provenance + geometry
    in WGS84.

``MODEL_VERSION_REGISTRY`` / ``ModelVersion``
    Registry-pinned version identifiers for each agriculture head. The
    orchestrator stamps the canonical ``"<name>-<semver>-<stage>"`` string
    onto every ``AgricultureDetection`` it emits.

Head dispatch
-------------
- ``"multispectral"``  -> ``CropStressSegmenter``
- ``"hyperspectral"``  -> ``CropStressSegmenter`` (operates on synthesised VIs)
- ``"rgb"``            -> ``PlantCounter`` + ``WeedDetector``

Sibling-domain isolation
------------------------
This package does NOT import from ``ml.inference.solar.*``,
``ml.inference.substation.*``, ``ml.inference.oil_gas.*``, or ``tnv/``.
The single sanctioned upstream surface is
``thermography.extract.agriculture`` (plus its ``.contract`` / ``.vi`` /
``.quality`` submodules where appropriate).
"""

from ml.inference.agriculture.detect import detect
from ml.inference.agriculture.record import AgricultureDetection
from ml.inference.agriculture._version import (
    MODEL_VERSION_REGISTRY,
    ModelVersion,
)

__all__ = [
    "detect",
    "AgricultureDetection",
    "MODEL_VERSION_REGISTRY",
    "ModelVersion",
]
