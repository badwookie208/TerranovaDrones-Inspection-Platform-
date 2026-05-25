from __future__ import annotations

from ml.inference.oil_gas.methane.detect import detect
from ml.inference.oil_gas.methane.record import MethaneDetection
from ml.inference.oil_gas.methane._version import (
    MODEL_VERSION_REGISTRY,
    ModelVersion,
)

__all__ = ["detect", "MethaneDetection", "MODEL_VERSION_REGISTRY", "ModelVersion"]
