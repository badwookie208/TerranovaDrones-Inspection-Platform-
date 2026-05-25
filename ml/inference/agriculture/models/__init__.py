from __future__ import annotations

"""Agriculture inspection heads (scaffold)."""

from ml.inference.agriculture.models.crop_stress_segmenter import (
    CropStressSegmenter,
)
from ml.inference.agriculture.models.plant_counter import PlantCounter
from ml.inference.agriculture.models.weed_detector import WeedDetector

__all__ = [
    "CropStressSegmenter",
    "PlantCounter",
    "WeedDetector",
]
