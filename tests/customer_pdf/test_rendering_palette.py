from __future__ import annotations

"""Tests for the severity → color palette."""

from tnv.customer_pdf.rendering.palette import SeverityPalette


def test_palette_returns_distinct_colors_per_severity():
    p = SeverityPalette()
    critical = p.color_for("critical")
    medium = p.color_for("medium")
    low = p.color_for("low")
    assert critical != medium != low
    # All in valid uint8 range.
    for color in (critical, medium, low):
        assert all(0 <= channel <= 255 for channel in color)


def test_palette_is_case_insensitive_and_strips_whitespace():
    p = SeverityPalette()
    assert p.color_for("Critical") == p.color_for("critical")
    assert p.color_for("  HIGH  ") == p.color_for("high")


def test_palette_unknown_severity_returns_grey():
    p = SeverityPalette()
    grey = p.color_for("")
    assert p.color_for("not-a-real-severity") == grey
    assert p.color_for(None) == grey  # type: ignore[arg-type]


def test_palette_unresolved_is_distinct_red():
    p = SeverityPalette()
    assert p.unresolved == p.color_for("critical")


def test_palette_accepts_custom_mapping():
    custom = SeverityPalette(mapping={"critical": (10, 20, 30), "": (0, 0, 0)})
    assert custom.color_for("critical") == (10, 20, 30)
