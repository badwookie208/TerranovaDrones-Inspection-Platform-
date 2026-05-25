from __future__ import annotations

"""
Solar PV thermal-defect inference package.

Public entry points
-------------------
``detect(extraction) -> list[SolarDetection]``
    Orchestrator that runs the thermal heads (hotspot segmentation, pattern
    classifier in refinement mode, soiling detector) on a single
    ``SolarThermalExtraction`` from ``thermography.extract.solar.contract``.

``SolarDetection``
    Rich downstream-locked record (tenant/site/mission/model_version stamped).
    Persists for audit; projects to ``tnv.classify.RawAnomaly`` via
    :meth:`SolarDetection.to_raw_anomaly` for the existing
    ``tnv/classify.py`` -> IEC TS 62446-3 severity pipeline.

``MODEL_VERSION_REGISTRY`` / ``ModelVersion``
    Registry-pinned version identifiers for each thermal head. The orchestrator
    stamps the canonical ``"<name>-<semver>-<stage>"`` string onto every
    ``SolarDetection`` it emits.
"""

from ml.inference.solar.thermal.detect import detect
from ml.inference.solar.thermal.record import SolarDetection
from ml.inference.solar.thermal._version import (
    MODEL_VERSION_REGISTRY,
    ModelVersion,
)

__all__ = ["detect", "SolarDetection", "MODEL_VERSION_REGISTRY", "ModelVersion"]
