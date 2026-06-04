from __future__ import annotations

"""Solar-vertical asset plugin.

Marker shapes by ``finding.component_type``:

* ``"panel"`` / ``"module"`` — square (the panel's footprint shape)
* ``"string"`` — narrow horizontal rectangle (a row of modules)
* anything else — circle (catch-all so unknown component types still
  draw something the operator can see)

Customer-PDF findings get the outline-only variant (3 px border,
transparent fill) + a "C" badge so the source tag is visible at a
glance per the brief's provenance discipline. UNRESOLVED findings
get a diamond overlay regardless of source.
"""

from PIL import ImageDraw, ImageFont

from tnv.customer_pdf.rendering.asset_plugins._base import (
    AssetPlugin,
    draw_filled_square,
    draw_label_text,
    draw_outline_square,
    draw_source_badge,
    draw_unresolved_flag,
)
from tnv.customer_pdf.rendering.palette import SeverityPalette
from tnv.customer_pdf.schema import Finding, FindingSource


_PANEL_TYPES = frozenset({"panel", "module"})
_STRING_TYPES = frozenset({"string", "str", "row"})

_PANEL_HALF = 8
_STRING_HALF_W = 14
_STRING_HALF_H = 4
_CIRCLE_RADIUS = 8


class SolarPlugin:
    name = "solar"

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

        if component_type in _PANEL_TYPES:
            if is_customer:
                draw_outline_square(draw, x_px, y_px, color, _PANEL_HALF)
            else:
                draw_filled_square(draw, x_px, y_px, color, _PANEL_HALF)
        elif component_type in _STRING_TYPES:
            self._draw_string(draw, x_px, y_px, color, is_customer)
        else:
            self._draw_circle(draw, x_px, y_px, color, is_customer)

        draw_unresolved_flag(draw, x_px, y_px, finding, palette)
        draw_source_badge(draw, x_px, y_px, finding, font)
        draw_label_text(draw, x_px, y_px, finding.component_id, font)

    # ------------------------------------------------------------------

    def _draw_string(
        self,
        draw: ImageDraw.ImageDraw,
        x: int,
        y: int,
        color: tuple[int, int, int],
        is_customer: bool,
    ) -> None:
        box = [
            x - _STRING_HALF_W,
            y - _STRING_HALF_H,
            x + _STRING_HALF_W,
            y + _STRING_HALF_H,
        ]
        if is_customer:
            draw.rectangle(box, outline=color, width=3)
        else:
            draw.rectangle(box, fill=color, outline=(27, 42, 74), width=2)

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
            draw.ellipse(box, fill=color, outline=(27, 42, 74), width=2)


# Module-level sanity check that we satisfy the Protocol — exercised
# by the tests but also documented here for readers.
_: AssetPlugin = SolarPlugin()
