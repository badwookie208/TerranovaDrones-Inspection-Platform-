from __future__ import annotations

"""
Electrical-substation inspection inference package.

Public entry points
-------------------
``detect(extraction) -> list[SubstationDetection]``
    Orchestrator that runs the substation heads on a single
    ``SubstationExtraction`` from ``thermography.extract.substation``.
    Dispatches on ``extraction.modality``:

      * ``thermal_radiometric`` -> component_classifier + thermal_anomaly_detector
      * ``uv_corona``           -> corona_detector
      * ``visual_rgb``          -> vegetation_encroachment + component_classifier

``SubstationDetection``
    Downstream-locked rich record (tenant / mission / site / model_version /
    NERC CIP classification stamped). Backend persists this for audit and
    working agreement #4 (model version + CRS recorded with every derived
    artifact). No projection to a legacy shape — substation is greenfield.

``MODEL_VERSION_REGISTRY`` / ``ModelVersion``
    Registry-pinned version identifiers for each substation head. The
    orchestrator stamps the canonical ``"<name>-<semver>-<stage>"`` string
    onto every ``SubstationDetection`` it emits.
"""

from ml.inference.substation.detect import detect
from ml.inference.substation.record import SubstationDetection
from ml.inference.substation._version import (
    MODEL_VERSION_REGISTRY,
    ModelVersion,
)

__all__ = [
    "detect",
    "SubstationDetection",
    "MODEL_VERSION_REGISTRY",
    "ModelVersion",
]
