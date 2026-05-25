from __future__ import annotations

"""
Inspection heads for the substation domain.

Four heads, three modalities
----------------------------
- ``component_classifier``      — runs on thermal AND visual RGB modalities;
                                  segments + classifies hardware components.
- ``thermal_anomaly_detector``  — consumes component output + the °C array;
                                  per-component two-pass ε correction and
                                  NETA Table 100.18 ΔT severity tiering.
- ``corona_detector``           — runs on UV / corona photon-count maps.
- ``vegetation_encroachment``   — runs on visual RGB.

Each head's ``predict`` requires ``tenant_id`` / ``mission_id`` / ``site_id``
/ ``model_version`` / ``nerc_cip_classification`` as keyword-only arguments
(working agreement #2 + #4; no ``"PLACEHOLDER"`` fallback). The orchestrator
``ml.inference.substation.detect.detect`` is the only sanctioned dispatcher.
"""

__all__: list[str] = []
