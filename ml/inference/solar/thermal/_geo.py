from __future__ import annotations

"""Thin re-export shim — implementation lives in the platform-wide ``geo`` package.

Kept as a domain-local module so head code can keep importing from ``_geo``
without churn.  New code should prefer importing from ``geo.transform`` directly.

Symbols re-exported
-------------------
``pixel_polygon_to_wgs84``
    Used by ``hotspot_unet.py`` and ``soiling_detector.py`` with the
    solar-domain calling convention:

        pixel_polygon_to_wgs84(polygon_px, geotransform, crs,
                                capture_pose=..., image_hw=...,
                                gsd_m_per_px=..., frame_index=...)

    Note: the solar domain passes its per-frame pose as ``capture_pose``,
    not ``pose``.  The shared ``geo.transform.pixel_polygon_to_wgs84``
    uses ``pose`` as the keyword name.  For backward compatibility this
    shim wraps the shared function to accept ``capture_pose`` as well.

Domain-specific note
--------------------
The ``gsd_m_per_px`` kwarg (computed by ``solar.rjpeg`` from altitude AGL +
intrinsics) is forwarded to the shared implementation, which prefers it over
the FOV-based GSD estimate.  This behaviour matches the original stub.
"""

import logging
from typing import Any, Optional

from shapely.geometry import Polygon

import geo.transform as _geo_transform


logger = logging.getLogger(__name__)


def pixel_polygon_to_wgs84(
    polygon_px: list[tuple[float, float]],
    geotransform: Optional[tuple[float, ...]],
    crs: Optional[str],
    *,
    capture_pose: Any = None,
    image_hw: Optional[tuple[int, int]] = None,
    gsd_m_per_px: Optional[float] = None,
    frame_index: Optional[int] = None,
) -> Optional[Polygon]:
    """Solar-domain shim: delegates to geo.transform.pixel_polygon_to_wgs84.

    Accepts ``capture_pose`` (the solar-domain kwarg name) and forwards it
    as ``pose`` to the shared implementation.  All other parameters are
    passed through unchanged.
    """
    return _geo_transform.pixel_polygon_to_wgs84(
        polygon_px,
        geotransform,
        crs,
        pose=capture_pose,
        image_hw=image_hw,
        gsd_m_per_px=gsd_m_per_px,
        frame_index=frame_index,
    )


__all__ = ["pixel_polygon_to_wgs84"]
