from __future__ import annotations

"""Solar-vertical asset plugin.

Marker shapes by ``finding.component_type``:

* ``"panel"`` / ``"module"`` — square (the panel's footprint shape)
* ``"string"`` — narrow horizontal rectangle (a row of modules)
* ``"combiner"`` / ``"combiner box"`` / ``"j-box"`` — upright
  rectangle (the BOS box's tall profile; PR #75, added because
  mature-fleet O&M cares more about combiner faults than panel
  hot spots)
* ``"inverter"`` / ``"central inverter"`` / ``"string inverter"``
  — hexagon (the loudest shape in the catalogue; matches the
  technician feedback that an inverter alarm dominates the map)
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
    draw_dismissed_overlay,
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
_COMBINER_TYPES = frozenset({
    "combiner", "combiner box", "j-box", "junction box", "recombiner",
})
_INVERTER_TYPES = frozenset({
    "inverter", "central inverter", "string inverter",
})

_PANEL_HALF = 8
_STRING_HALF_W = 14
_STRING_HALF_H = 4
_COMBINER_HALF_W = 6
_COMBINER_HALF_H = 10
_INVERTER_RADIUS = 14
_CIRCLE_RADIUS = 8

_NAVY = (27, 42, 74)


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
        elif component_type in _COMBINER_TYPES:
            self._draw_combiner(draw, x_px, y_px, color, is_customer)
        elif component_type in _INVERTER_TYPES:
            self._draw_inverter(draw, x_px, y_px, color, is_customer)
        else:
            self._draw_circle(draw, x_px, y_px, color, is_customer)

        draw_unresolved_flag(draw, x_px, y_px, finding, palette)
        draw_source_badge(draw, x_px, y_px, finding, font)
        draw_label_text(draw, x_px, y_px, finding.component_id, font)
        # Dismissed cross draws LAST so it sits visibly on top of
        # both the marker and the label — the "looked at this and
        # waived it" signal needs to dominate read order.
        draw_dismissed_overlay(draw, x_px, y_px, finding)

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
            draw.rectangle(box, fill=color, outline=_NAVY, width=2)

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

    def _draw_combiner(
        self,
        draw: ImageDraw.ImageDraw,
        x: int,
        y: int,
        color: tuple[int, int, int],
        is_customer: bool,
    ) -> None:
        """Upright rectangle — the BOS combiner box's tall profile.
        Visually paired with the string's horizontal bar so the
        operator can read the inverter/string/combiner hierarchy off
        the map at a glance."""
        box = [
            x - _COMBINER_HALF_W,
            y - _COMBINER_HALF_H,
            x + _COMBINER_HALF_W,
            y + _COMBINER_HALF_H,
        ]
        if is_customer:
            draw.rectangle(box, outline=color, width=3)
        else:
            draw.rectangle(box, fill=color, outline=_NAVY, width=2)

    def _draw_inverter(
        self,
        draw: ImageDraw.ImageDraw,
        x: int,
        y: int,
        color: tuple[int, int, int],
        is_customer: bool,
    ) -> None:
        """Flat-topped regular hexagon — the loudest shape in the
        plugin catalogue. Inverter alarms dominate the map for
        mature fleets; the shape size + 6-vertex silhouette make
        the marker stand out from panels (squares) and combiners
        (rectangles) even before color reads."""
        r = _INVERTER_RADIUS
        half_height = int(r * 0.866)  # cos(30°)
        half_width = r // 2
        points = [
            (x - r, y),
            (x - half_width, y - half_height),
            (x + half_width, y - half_height),
            (x + r, y),
            (x + half_width, y + half_height),
            (x - half_width, y + half_height),
        ]
        if is_customer:
            draw.polygon(points, outline=color, width=3)
        else:
            draw.polygon(points, fill=color, outline=_NAVY)


# Module-level sanity check that we satisfy the Protocol — exercised
# by the tests but also documented here for readers.
_: AssetPlugin = SolarPlugin()
