from __future__ import annotations

"""Tests for the substation asset plugin (PR #69 follow-on to PR D).

Same testing style as the solar plugin tests — render onto a fresh
200×200 transparent PIL image, then assert via:

* pixel sampling at known centre + boundary positions for shape
  identity (filled vs outline)
* bounding-box width/height ratio for shape distinction (bay vs
  square vs circle)
* badge-helper invocation in isolation for the customer-PDF source
  distinction (same pattern as the solar plugin tests, which avoided
  brittleness against Pillow font-metric shifts).
"""

from PIL import Image, ImageDraw, ImageFont

from tnv.customer_pdf.rendering.asset_plugins import (
    SolarPlugin,
    SubstationPlugin,
    default_plugin,
    plugin_for_vertical,
)
from tnv.customer_pdf.rendering.palette import SeverityPalette
from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Finding,
    FindingSource,
    PixelPosition,
)


def _draw_target():
    image = Image.new("RGBA", (200, 200), (255, 255, 255, 255))
    return image, ImageDraw.Draw(image), ImageFont.load_default(size=10)


def _finding(
    *,
    source: FindingSource = FindingSource.OWN_INSPECTION,
    component_type: str = "bay",
    component_id: str = "BAY-01",
    severity: str = "high",
    confidence_tier: ConfidenceTier = ConfidenceTier.STANDARD_GPS_M,
) -> Finding:
    f = Finding.new(
        source=source,
        component_id=component_id,
        component_type=component_type,
        severity=severity,
    )
    f.confidence_tier = confidence_tier
    f.pixel_position = PixelPosition(col=100, row=100)
    return f


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def test_plugin_for_vertical_substation():
    assert isinstance(plugin_for_vertical("substation"), SubstationPlugin)


def test_default_plugin_still_solar():
    """Sanity: adding substation didn't change the default."""
    assert isinstance(default_plugin(), SolarPlugin)


def test_plugin_for_vertical_case_insensitive():
    assert isinstance(plugin_for_vertical("SUBSTATION"), SubstationPlugin)


# ---------------------------------------------------------------------------
# Shape dispatch
# ---------------------------------------------------------------------------


def _shape_bbox(image: Image.Image, window: range) -> tuple[int, int]:
    """Bounding-box (width, height) of non-white pixels in a window
    around the marker centre. Used to assert shape identity without
    spot-checking specific pixels (which broke against Pillow font
    metric shifts in PR D)."""
    xs: list[int] = []
    ys: list[int] = []
    for x in window:
        for y in window:
            if image.getpixel((x, y)) != (255, 255, 255, 255):
                xs.append(x)
                ys.append(y)
    width = (max(xs) - min(xs)) if xs else 0
    height = (max(ys) - min(ys)) if ys else 0
    return width, height


def test_bay_marker_is_wider_than_tall():
    image, draw, font = _draw_target()
    finding = _finding(component_type="bay", component_id="BAY-01")
    SubstationPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Look ±14 px around centre — avoids label/badge spill.
    width, height = _shape_bbox(image, range(85, 116))
    assert width > height


def test_transformer_marker_is_roughly_square():
    image, draw, font = _draw_target()
    finding = _finding(component_type="transformer", component_id="XFMR-01")
    SubstationPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    width, height = _shape_bbox(image, range(89, 112))
    # Square: width and height should be close (within 2 px).
    assert abs(width - height) <= 2


def test_breaker_marker_is_diamond_centre_filled():
    image, draw, font = _draw_target()
    finding = _finding(component_type="breaker", component_id="CB-01")
    SubstationPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Diamond filled for own_inspection → center is the severity colour.
    assert image.getpixel((100, 100)) != (255, 255, 255, 255)
    # Diamond corner (8 px) → top, right, bottom, left points hit.
    for dx, dy in ((0, -8), (8, 0), (0, 8), (-8, 0)):
        px = image.getpixel((100 + dx, 100 + dy))
        assert px != (255, 255, 255, 255), f"diamond point at ({dx},{dy}) missing"


def test_bushing_marker_is_small_circle():
    image, draw, font = _draw_target()
    finding = _finding(component_type="bushing", component_id="BSH-01")
    SubstationPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Bushing radius is 5 — at distance 8 we should be OUTSIDE the
    # circle, on white.
    assert image.getpixel((108, 100)) == (255, 255, 255, 255)
    # At distance 3 we're inside.
    assert image.getpixel((100, 103)) != (255, 255, 255, 255)


def test_unknown_component_type_draws_circle():
    image, draw, font = _draw_target()
    finding = _finding(component_type="relay", component_id="R-01")
    SubstationPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Circle radius 8 — diagonal corner at (8, 8) is outside the
    # circle (11.3 px from centre), should be white.
    assert image.getpixel((108, 108)) == (255, 255, 255, 255)
    # On-axis at radius 8 is on the edge.
    assert image.getpixel((100, 108)) != (255, 255, 255, 255)


# ---------------------------------------------------------------------------
# Customer / own provenance distinction
# ---------------------------------------------------------------------------


def test_bay_customer_pdf_is_outline_only():
    """Center pixel of an outline-only rectangle is the original
    background colour (white)."""
    image, draw, font = _draw_target()
    finding = _finding(
        source=FindingSource.CUSTOMER_PDF,
        component_type="bay",
        component_id="BAY-X",
    )
    SubstationPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    assert image.getpixel((100, 100)) == (255, 255, 255, 255)
    # But the bay border (at ±12 px x-offset) is the severity color.
    assert image.getpixel((88, 100)) != (255, 255, 255, 255)


def test_transformer_customer_pdf_is_outline_only():
    image, draw, font = _draw_target()
    finding = _finding(
        source=FindingSource.CUSTOMER_PDF,
        component_type="transformer",
        component_id="XFMR-X",
    )
    SubstationPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    assert image.getpixel((100, 100)) == (255, 255, 255, 255)


def test_diamond_customer_pdf_is_outline_only():
    image, draw, font = _draw_target()
    finding = _finding(
        source=FindingSource.CUSTOMER_PDF,
        component_type="breaker",
        component_id="CB-X",
    )
    SubstationPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Diamond outline-only → centre is still white, edge is colored.
    assert image.getpixel((100, 100)) == (255, 255, 255, 255)
    assert image.getpixel((100, 92)) != (255, 255, 255, 255)


# ---------------------------------------------------------------------------
# UNRESOLVED overlay (inherited from shared primitives) still fires
# ---------------------------------------------------------------------------


def test_unresolved_finding_gets_diamond_flag_on_substation():
    image, draw, font = _draw_target()
    finding = _finding(
        component_type="transformer",
        confidence_tier=ConfidenceTier.UNRESOLVED,
        severity="",
    )
    SubstationPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Diamond overlay top point (10 px above centre) should be marked.
    assert image.getpixel((100, 90)) != (255, 255, 255, 255)


def test_substation_dismissed_finding_draws_grey_cross():
    """Substation plugin honors the PR #80 DISMISSED overlay via the
    same _base primitive solar uses."""
    from tnv.customer_pdf.schema import ReviewState

    image, draw, font = _draw_target()
    finding = _finding(component_type="transformer", component_id="XFMR-D")
    finding.review_state = ReviewState.DISMISSED
    SubstationPlugin().render_marker(
        draw, 100, 100, finding, SeverityPalette(), font
    )
    # Centre on the diagonal → painted grey.
    assert image.getpixel((100, 100)) == (130, 130, 130, 255)
    # Cross corners painted.
    for dx, dy in ((-12, -12), (12, 12), (-12, 12), (12, -12)):
        assert image.getpixel((100 + dx, 100 + dy)) == (130, 130, 130, 255)
