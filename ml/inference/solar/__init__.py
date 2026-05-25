from __future__ import annotations

"""
Solar PV inspection inference package.

Domain entry points live under sub-packages by modality:

  - ``ml.inference.solar.thermal``  — thermal (LWIR) defect detection on the
    calibrated °C arrays emitted by ``thermography.extract.solar``.

RGB defect detection (cell cracks, snail trails, delamination, vegetation
encroachment) will land under ``ml.inference.solar.rgb`` in a later work
package; nothing is exported from this top-level package yet so callers
explicitly import from the modality they need.
"""

__all__: list[str] = []
