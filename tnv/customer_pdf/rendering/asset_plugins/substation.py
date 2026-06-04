from __future__ import annotations

"""Substation asset plugin.

Substation inspections fly oblique (not nadir) and the GeoTIFF ortho
is usually a partial / lower-resolution view of the yard. Marker
shapes mirror the equipment footprints the operator sees in the
review pane:

* ``"bay"`` / ``"feeder"`` — large filled rectangle representing the
  bay area on the substation slab (24×16 px nominal).
* ``"transformer"`` / ``"xfmr"`` — filled square (the transformer
  unit's footprint, matches the panel marker from
  :class:`SolarPlugin` shape-wise but a touch bigger).
* ``"breaker"`` / ``"disconnect"`` / ``"switch"`` — diamond (rotated
  square evokes the mechanical-equipment schematic glyph).
* ``"bushing"`` / ``"insulator"`` — small filled circle.
* anything else — circle (catch-all so unknown classes still draw).

Customer-PDF findings get outline-only variants of every shape + the
"C" badge above per the brief's provenance discipline; UNRESOLVED
findings get the diamond overlay regardless of source.
"""

from PIL import ImageDraw, ImageFont

from tnv.customer_pdf.rendering.asset_plugins._base import (
    AssetPlugin,
    draw_dismissed_overlay,
    draw_filled_square,
    draw_label_text,
    draw_outline_square,
    draw_source_badge,
    draw_unresolved_flag,
)
from tnv.customer_pdf.rendering.palette import SeverityPalette
from tnv.customer_pdf.schema import Finding, FindingSource


_BAY_TYPES = frozenset({"bay", "feeder", "bay/feeder"})
_TRANSFORMER_TYPES = frozenset({"transformer", "xfmr", "power transformer"})
_BREAKER_TYPES = frozenset({
    "breaker", "circuit breaker", "disconnect", "disconnector", "switch",
})
_BUSHING_TYPES = frozenset({"bushing", "insulator"})

_BAY_HALF_W = 12
_BAY_HALF_H = 8
_XFMR_HALF = 9
_DIAMOND_HALF = 9
_BUSHING_RADIUS = 5
_CIRCLE_RADIUS = 8

_NAVY = (27, 42, 74)


class SubstationPlugin:
    name = "substation"

    def render_marker(
        self,
        draw: ImageDraw.ImageDraw,
        x_px: int,
        y_px: int,
        finding: Finding,
        palette: SeverityPalette,
        font: ImageFont.ImageFont,
    ) -> None:
        color = palette.color_for(finding.severity)
        component_type = (finding.component_type or "").strip().lower()
        is_customer = finding.source == FindingSource.CUSTOMER_PDF

        if component_type in _BAY_TYPES:
            self._draw_bay(draw, x_px, y_px, color, is_customer)
        elif component_type in _TRANSFORMER_TYPES:
            if is_customer:
                draw_outline_square(draw, x_px, y_px, color, _XFMR_HALF)
            else:
                draw_filled_square(draw, x_px, y_px, color, _XFMR_HALF)
        elif component_type in _BREAKER_TYPES:
            self._draw_diamond(draw, x_px, y_px, color, is_customer)
        elif component_type in _BUSHING_TYPES:
            self._draw_bushing(draw, x_px, y_px, color, is_customer)
        else:
            self._draw_circle(draw, x_px, y_px, color, is_customer)

        draw_unresolved_flag(draw, x_px, y_px, finding, palette)
        draw_source_badge(draw, x_px, y_px, finding, font)
        draw_label_text(draw, x_px, y_px, finding.component_id, font)
        draw_dismissed_overlay(draw, x_px, y_px, finding)

    # ------------------------------------------------------------------

    def _draw_bay(
        self,
        draw: ImageDraw.ImageDraw,
        x: int,
        y: int,
        color: tuple[int, int, int],
        is_customer: bool,
    ) -> None:
        box = [
            x - _BAY_HALF_W,
            y - _BAY_HALF_H,
            x + _BAY_HALF_W,
            y + _BAY_HALF_H,
        ]
        if is_customer:
            draw.rectangle(box, outline=color, width=3)
        else:
            draw.rectangle(box, fill=color, outline=_NAVY, width=2)

    def _draw_diamond(
        self,
        draw: ImageDraw.ImageDraw,
        x: int,
        y: int,
        color: tuple[int, int, int],
        is_customer: bool,
    ) -> None:
        points = [
            (x, y - _DIAMOND_HALF),
            (x + _DIAMOND_HALF, y),
            (x, y + _DIAMOND_HALF),
            (x - _DIAMOND_HALF, y),
        ]
        if is_customer:
            draw.polygon(points, outline=color, width=3)
        else:
            draw.polygon(points, fill=color, outline=_NAVY)

    def _draw_bushing(
        self,
        draw: ImageDraw.ImageDraw,
        x: int,
        y: int,
        color: tuple[int, int, int],
        is_customer: bool,
    ) -> None:
        box = [
            x - _BUSHING_RADIUS,
            y - _BUSHING_RADIUS,
            x + _BUSHING_RADIUS,
            y + _BUSHING_RADIUS,
        ]
        if is_customer:
            draw.ellipse(box, outline=color, width=2)
        else:
            draw.ellipse(box, fill=color, outline=_NAVY, width=2)

    def _draw_circle(
        self,
        draw: ImageDraw.ImageDraw,
        x: int,
        y: int,
        color: tuple[int, int, int],
        is_customer: bool,
    ) -> None:
        box = [
            x - _CIRCLE_RADIUS,
            y - _CIRCLE_RADIUS,
            x + _CIRCLE_RADIUS,
            y + _CIRCLE_RADIUS,
        ]
        if is_customer:
            draw.ellipse(box, outline=color, width=3)
        else:
            draw.ellipse(box, fill=color, outline=_NAVY, width=2)


# Module-level sanity check — same pattern as SolarPlugin.
_: AssetPlugin = SubstationPlugin()
