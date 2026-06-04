from __future__ import annotations

"""Tests for the solar asset plugin's marker logic.

We render onto a fresh 200×200 transparent PIL image and inspect the
result. The plugin's contract is exercised via the actual ImageDraw
path so we catch regressions in how Pillow accepts the geometry
arguments (e.g. the rectangle outline-width API has shifted between
Pillow versions).
"""

from PIL import Image, ImageDraw, ImageFont

from tnv.customer_pdf.rendering.asset_plugins import (
    SolarPlugin,
    default_plugin,
    plugin_for_vertical,
)
from tnv.customer_pdf.rendering.palette import SeverityPalette
from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Coordinates,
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
    component_type: str = "panel",
    component_id: str = "MOD-01",
    severity: str = "high",
    confidence_tier: ConfidenceTier = ConfidenceTier.STANDARD_GPS_M,
    coordinates: Coordinates | None = None,
) -> Finding:
    f = Finding.new(
        source=source,
        component_id=component_id,
        component_type=component_type,
        severity=severity,
        coordinates=coordinates,
    )
    f.confidence_tier = confidence_tier
    f.pixel_position = PixelPosition(col=100, row=100)
    return f


def test_default_plugin_is_solar():
    assert isinstance(default_plugin(), SolarPlugin)


def test_plugin_for_vertical_solar():
    assert isinstance(plugin_for_vertical("solar"), SolarPlugin)


def test_plugin_for_unknown_vertical_falls_back_to_solar():
    assert isinstance(plugin_for_vertical("not-a-vertical"), SolarPlugin)
    assert isinstance(plugin_for_vertical(""), SolarPlugin)


def test_panel_marker_paints_a_filled_square_for_own_inspection():
    image, draw, font = _draw_target()
    finding = _finding(component_type="panel", severity="high")
    SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Center pixel should be the severity color (orange-ish for "high"),
    # not pure white.
    px = image.getpixel((100, 100))
    assert px != (255, 255, 255, 255)
    assert px[0] > 150  # red channel dominated by orange


def test_customer_pdf_marker_is_outline_only_with_white_center():
    image, draw, font = _draw_target()
    finding = _finding(
        source=FindingSource.CUSTOMER_PDF,
        component_type="panel",
        severity="critical",
    )
    SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Center pixel should still be white (outline-only, no fill).
    assert image.getpixel((100, 100)) == (255, 255, 255, 255)
    # Edge of the square (8 px out) should be the severity color.
    px = image.getpixel((92, 100))
    assert px[0] > 150


def test_customer_pdf_marker_paints_a_badge_above():
    image, draw, font = _draw_target()
    finding = _finding(source=FindingSource.CUSTOMER_PDF)
    SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Badge sits at (x+6, y-18) to (x+20, y-4); spot-check that area
    # is no longer pure white.
    region_changed = any(
        image.getpixel((100 + 6 + dx, 100 - 18 + dy)) != (255, 255, 255, 255)
        for dx in range(0, 14, 2)
        for dy in range(0, 14, 2)
    )
    assert region_changed


def test_draw_source_badge_only_fires_for_customer_pdf():
    """Test the badge helper in isolation. Customer findings get an
    overlay; own-inspection findings leave the canvas untouched."""
    from tnv.customer_pdf.rendering.asset_plugins._base import draw_source_badge

    def _count_non_white(source):
        image, draw, font = _draw_target()
        finding = _finding(source=source)
        draw_source_badge(draw, 100, 100, finding, font)
        return sum(
            1
            for x in range(200)
            for y in range(200)
            if image.getpixel((x, y)) != (255, 255, 255, 255)
        )

    assert _count_non_white(FindingSource.OWN_INSPECTION) == 0
    assert _count_non_white(FindingSource.CUSTOMER_PDF) > 0


def test_unresolved_finding_gets_diamond_flag():
    image, draw, font = _draw_target()
    finding = _finding(confidence_tier=ConfidenceTier.UNRESOLVED, severity="")
    SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Diamond outline points: (100, 90), (110, 100), (100, 110), (90, 100).
    # Spot-check one of them changed from white.
    assert image.getpixel((100, 90)) != (255, 255, 255, 255)


def test_string_marker_is_wider_than_tall():
    """The string marker is a horizontal rectangle — the bounding box
    of non-white pixels should be wider than it is tall."""
    image, draw, font = _draw_target()
    finding = _finding(component_id="STR-01", component_type="string")
    SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)

    # Find the bounding box of non-white, non-label-text pixels in a
    # local window around the centre (avoid the label which extends to
    # the right).
    xs: list[int] = []
    ys: list[int] = []
    for x in range(80, 121):  # 20 px left/right of center, stays clear of label
        for y in range(80, 121):
            if image.getpixel((x, y)) != (255, 255, 255, 255):
                xs.append(x)
                ys.append(y)
    width = max(xs) - min(xs)
    height = max(ys) - min(ys)
    assert width > height


def test_unknown_component_type_draws_circle():
    image, draw, font = _draw_target()
    finding = _finding(component_type="transformer", severity="high")
    SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Circle bounding box ±8 px; spot-check a corner OUTSIDE the
    # circle (8,8 offset is ~11 px diagonal, just outside the
    # 8-radius circle).
    assert image.getpixel((108, 108)) == (255, 255, 255, 255)
    # And one inside on-axis.
    assert image.getpixel((100, 108)) != (255, 255, 255, 255)


def _shape_bbox(image, window):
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


# ---------------------------------------------------------------------------
# Combiner + inverter (PR #75)
# ---------------------------------------------------------------------------


def test_combiner_marker_is_taller_than_wide():
    """Combiner box's tall profile — opposite axis from string's
    horizontal bar so they're visually distinguishable on the map."""
    image, draw, font = _draw_target()
    finding = _finding(component_type="combiner", component_id="CB-01")
    SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Tight window — combiner is only 12 px wide, so even a 110 right
    # bound would catch label glyphs at (x+10, y-8).
    width, height = _shape_bbox(image, range(85, 110))
    assert height > width


def test_combiner_synonyms_route_to_same_shape():
    """`combiner box`, `j-box`, `junction box`, `recombiner` all
    map to the upright rectangle."""
    for alias in ("combiner box", "j-box", "junction box", "recombiner"):
        image, draw, font = _draw_target()
        finding = _finding(component_type=alias)
        SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
        width, height = _shape_bbox(image, range(85, 110))
        assert height > width, f"{alias!r} did not draw an upright rectangle"


def test_inverter_marker_is_larger_than_panel():
    """Inverter alarms dominate the map for mature fleets — the
    shape needs to be visibly bigger than a panel marker."""
    image_panel, draw_p, font = _draw_target()
    SolarPlugin().render_marker(
        draw_p, 100, 100, _finding(component_type="panel"), SeverityPalette(), font,
    )
    panel_w, panel_h = _shape_bbox(image_panel, range(85, 116))

    image_inv, draw_i, font = _draw_target()
    SolarPlugin().render_marker(
        draw_i, 100, 100, _finding(component_type="inverter"), SeverityPalette(), font,
    )
    inv_w, inv_h = _shape_bbox(image_inv, range(80, 121))
    assert inv_w > panel_w
    assert inv_h > panel_h


def test_inverter_synonyms_route_to_same_shape():
    for alias in ("inverter", "central inverter", "string inverter"):
        image, draw, font = _draw_target()
        finding = _finding(component_type=alias)
        SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
        # Hexagon has 6 vertices around radius 14 — the left vertex
        # at (86, 100) and right at (114, 100) should both be coloured.
        assert image.getpixel((86, 100)) != (255, 255, 255, 255), f"{alias!r} missing left vertex"
        assert image.getpixel((114, 100)) != (255, 255, 255, 255), f"{alias!r} missing right vertex"


def test_combiner_customer_pdf_is_outline_only():
    image, draw, font = _draw_target()
    finding = _finding(
        source=FindingSource.CUSTOMER_PDF,
        component_type="combiner",
        component_id="CB-X",
    )
    SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Outline-only rectangle → centre stays the background colour.
    assert image.getpixel((100, 100)) == (255, 255, 255, 255)
    # But the upright sides are coloured.
    assert image.getpixel((94, 100)) != (255, 255, 255, 255)


def test_inverter_customer_pdf_is_outline_only():
    image, draw, font = _draw_target()
    finding = _finding(
        source=FindingSource.CUSTOMER_PDF,
        component_type="inverter",
        component_id="INV-X",
    )
    SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # Hexagon outline only → centre still background.
    assert image.getpixel((100, 100)) == (255, 255, 255, 255)
    # Left vertex coloured.
    assert image.getpixel((86, 100)) != (255, 255, 255, 255)


# ---------------------------------------------------------------------------
# DISMISSED overlay (PR #80)
# ---------------------------------------------------------------------------


def _count_grey_pixels(image) -> int:
    """Tally pixels that match the DISMISSED overlay grey (130,130,130)."""
    grey = (130, 130, 130, 255)
    return sum(
        1
        for x in range(image.width)
        for y in range(image.height)
        if image.getpixel((x, y)) == grey
    )


def test_dismissed_finding_draws_grey_cross():
    from tnv.customer_pdf.schema import ReviewState

    image, draw, font = _draw_target()
    finding = _finding(component_id="MOD-D")
    finding.review_state = ReviewState.DISMISSED
    SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    # The diagonals span ±12 px; some grey pixels MUST exist on the
    # canvas after rendering.
    assert _count_grey_pixels(image) > 0
    # Specifically, the centre should be on one of the diagonals.
    assert image.getpixel((100, 100)) == (130, 130, 130, 255)
    # And the four corners of the cross.
    for dx, dy in ((-12, -12), (12, 12), (-12, 12), (12, -12)):
        assert image.getpixel((100 + dx, 100 + dy)) == (130, 130, 130, 255), (
            f"cross corner ({dx},{dy}) not painted"
        )


def test_pending_finding_does_not_draw_grey_cross():
    image, draw, font = _draw_target()
    finding = _finding(component_id="MOD-P")
    # Default review_state is PENDING.
    SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    assert _count_grey_pixels(image) == 0


def test_confirmed_finding_does_not_draw_grey_cross():
    from tnv.customer_pdf.schema import ReviewState

    image, draw, font = _draw_target()
    finding = _finding(component_id="MOD-C")
    finding.review_state = ReviewState.CONFIRMED
    SolarPlugin().render_marker(draw, 100, 100, finding, SeverityPalette(), font)
    assert _count_grey_pixels(image) == 0


def test_dismissed_helper_fires_only_for_dismissed_finding():
    """Test the primitive in isolation — same pattern as
    test_draw_source_badge_only_fires_for_customer_pdf."""
    from tnv.customer_pdf.rendering.asset_plugins._base import (
        draw_dismissed_overlay,
    )
    from tnv.customer_pdf.schema import ReviewState

    def _count_non_white(review_state):
        image, draw, _ = _draw_target()
        finding = _finding()
        finding.review_state = review_state
        draw_dismissed_overlay(draw, 100, 100, finding)
        return sum(
            1
            for x in range(200)
            for y in range(200)
            if image.getpixel((x, y)) != (255, 255, 255, 255)
        )

    assert _count_non_white(ReviewState.PENDING) == 0
    assert _count_non_white(ReviewState.CONFIRMED) == 0
    assert _count_non_white(ReviewState.DISMISSED) > 0


def test_label_text_renders_with_white_halo():
    image, draw, font = _draw_target()
    finding = _finding(component_id="MOD-42")
    SolarPlugin().render_marker(draw, 50, 50, finding, SeverityPalette(), font)
    # Label is drawn at (x+10, y-8). Some non-white pixels should
    # appear in that region.
    label_region_modified = any(
        image.getpixel((50 + 10 + dx, 50 - 8 + dy)) != (255, 255, 255, 255)
        for dx in range(0, 40)
        for dy in range(0, 14)
    )
    assert label_region_modified
