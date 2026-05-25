from __future__ import annotations

from ml.inference.oil_gas.methane.models.ogi_plume_unet import OgiPlumeUNet
from ml.inference.oil_gas.methane.models.tdlas_plume_detector import (
    TdlasPlumeDetector,
)
from ml.inference.oil_gas.methane.models.hyperspectral_plume_detector import (
    HyperspectralPlumeDetector,
)

__all__ = [
    "OgiPlumeUNet",
    "TdlasPlumeDetector",
    "HyperspectralPlumeDetector",
]
