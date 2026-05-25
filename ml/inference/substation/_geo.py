from __future__ import annotations

"""Thin re-export shim — implementation lives in the platform-wide ``geo`` package.

Kept as a domain-local module so head code can keep importing from ``_geo``
without churn.  New code should prefer importing from ``geo.transform`` directly.

Symbols re-exported
-------------------
``pixel_polygon_to_wgs84``
    Used by ``component_classifier.py``, ``corona_detector.py``, and
    ``vegetation_encroachment.py`` with the substation calling convention:

        pixel_polygon_to_wgs84(polygon_px, geotransform=None, crs=None,
                                pose=capture_pose, image_hw=(h, w))

    The ``pose`` kwarg name matches the shared ``geo.transform`` API directly,
    so no adapter wrapper is needed.

Domain-specific note
--------------------
Substation captures are often non-nadir (walk-around inspections of equipment
at varying heights).  The flat-earth per-frame path is acknowledged-coarse for
these captures.  A WARNING is emitted by the shared implementation on every
per-frame invocation so the audit trail captures the approximation.
"""

from geo.transform import pixel_polygon_to_wgs84  # noqa: F401

__all__ = ["pixel_polygon_to_wgs84"]
