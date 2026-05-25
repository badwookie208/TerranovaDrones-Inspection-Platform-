from __future__ import annotations

"""
Evaluation harness for electrical-substation inspection heads.

Two modules:

- ``metrics.py``  — pure-Python metric implementations: per-class
  precision/recall + macro F1 (component classification), Hungarian-
  matched anomaly F1, NETA tier confusion matrix, corona-severity MAE.
- ``evaluate.py`` — wraps the orchestrator and emits a JSON report.

Documented benchmark target: the **IEEE PES Substation Inspection
benchmarks**. Do NOT fabricate metric numbers anywhere in this harness;
all values that ship to customers or model cards must come from runs of
``evaluate.py`` against documented ground truth.
"""

__all__: list[str] = []
