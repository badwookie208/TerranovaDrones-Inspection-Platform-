from __future__ import annotations

"""Thin re-export shim — implementation lives in the platform-wide ``geo`` package.

Kept as a domain-local module so head code can keep importing from ``_geo``
without churn.  New code should prefer importing from ``geo.transform`` directly.

Symbols re-exported
-------------------
``_pixel_polygon_to_wgs84``
    Used by ``ogi_plume_unet.py`` and ``hyperspectral_plume_detector.py`` with
    the methane-domain calling convention:

        _pixel_polygon_to_wgs84(pose, polygon, image_hw=..., sensor=...)

    where ``pose`` is the FIRST positional argument.  This differs from every
    other domain.  The adapter in ``geo.transform`` normalises this to the
    shared implementation — see ``geo.transform._pixel_polygon_to_wgs84``.

Domain-specific note
--------------------
No domain-specific helpers remain in this shim.  The ``sensor`` and
``frame_index`` kwargs that existed only for audit-log context in the old
implementation are preserved in the adapter signature inside ``geo.transform``.
"""

from geo.transform import _pixel_polygon_to_wgs84  # noqa: F401

__all__ = ["_pixel_polygon_to_wgs84"]
