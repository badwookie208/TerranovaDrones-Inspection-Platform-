from __future__ import annotations

"""
Training scaffolds for electrical-substation inspection heads.

Two training entry points
-------------------------
- ``component_classifier_train.py`` — multiclass cross-entropy training for
  the ``ComponentClassifier`` head over substation-component crops.
- ``thermal_anomaly_train.py``      — trains a small per-class ΔT
  bias-correction layer that ``ThermalAnomalyDetector`` will load in the
  candidate stage. The detector itself is rule-based; the learned piece
  is a calibration override only.

Dataset format is unresolved for both — see each module's docstring and
the corresponding model card under ``ml/cards/substation/``. There is no
``if __name__ == "__main__"`` block in either; training is driven via a
config dict from the orchestration layer.
"""

__all__: list[str] = []
