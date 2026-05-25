from __future__ import annotations

"""Thin re-export shim — implementation lives in the platform-wide ``geo`` package.

Kept as a domain-local module so head code can keep importing from ``_geo``
without churn.  New code should prefer importing from ``geo.transform`` and
``geo.metrics`` directly.

Symbols re-exported
-------------------
``pixel_polygon_to_wgs84``
    Used by ``crop_stress_segmenter.py``, ``plant_counter.py``, and
    ``weed_detector.py``.  Agriculture passes ``pose=capture_pose`` which
    matches the shared ``geo.transform`` API directly — no adapter needed.

    Note: agriculture's ``AgCapturePose`` uses ``lat``/``lon``/``yaw`` field
    spellings (without the ``_deg`` suffix) rather than ``lat_deg``/``lon_deg``/
    ``yaw_deg``.  The shared implementation handles both spellings via
    ``getattr`` fallback chains — see ``geo.transform._perframe_pixel_to_world_coords``.

``polygon_area_in_acres``
    Used by ``crop_stress_segmenter.py``, ``plant_counter.py``, and
    ``weed_detector.py`` to compute ``area_acres`` on each detection.  The
    shared implementation in ``geo.metrics`` is functionally identical to the
    old ``_geo.py`` version but is keyword-argument-only for ``fallback_crs``
    (previously a positional ``crs`` argument).

    DRIFT NOTE: The old agriculture ``_geo.polygon_area_in_acres`` had the
    signature ``polygon_area_in_acres(polygon_wgs84, crs="EPSG:4326")``.
    The shared version uses ``polygon_area_in_acres(polygon_wgs84, *, fallback_crs="EPSG:4326")``.
    All three agriculture call sites pass only the first positional argument
    (no ``crs`` override), so this change is backward-compatible for the
    existing callers.  New code should use ``fallback_crs=`` explicitly.
"""

from geo.transform import pixel_polygon_to_wgs84  # noqa: F401
from geo.metrics import polygon_area_in_acres  # noqa: F401

__all__ = [
    "pixel_polygon_to_wgs84",
    "polygon_area_in_acres",
]
