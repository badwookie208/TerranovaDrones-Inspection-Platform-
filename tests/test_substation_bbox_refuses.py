"""`_polygon_pixel_bbox` must never invent a pixel window.

Until 2026-09-06 it ignored the polygon and returned a fixed rectangle centred
on the array. Every component in a frame was therefore priced off the SAME
central window, and the caller's `bbox is None` skip branch could never fire.

It did not fail — it produced a well-formed, plausible temperature for every
component, which flowed into `peak_temp_c`, `delta_t_ambient_c`, the NETA
`severity_tier`, and from 2026-09-06 into a human-confirmed customer
deliverable.

⚠️ THE TEST THAT MISSED IT. My own probe that day planted a 65 K fault at rows
310-330, cols 300-340 of a 640x640 array. The centre is (320, 320) and the
window was rows/cols 240..400 — the fault sat entirely INSIDE the region the
code always read. It reported 82.9 °C and I recorded the long-standing
"returns the centre of the frame" symptom as REFUTED. The test could not have
failed. The cases below place the fault OFF centre for exactly that reason.
"""
from __future__ import annotations

import numpy as np
import pytest

from ml.inference.substation.models.thermal_anomaly_detector import (
    _polygon_pixel_bbox,
)

shapely_geometry = pytest.importorskip(
    "shapely.geometry",
    reason="shapely backs the component-classifier geometry this guards",
)
Polygon = shapely_geometry.Polygon


def _poly(minx, miny, maxx, maxy):
    return Polygon([(minx, miny), (maxx, miny), (maxx, maxy), (minx, maxy)])


def test_a_polygon_never_yields_a_pixel_window():
    """No inverse projector exists, so there is no honest window to return."""
    assert _polygon_pixel_bbox(_poly(-102.60, 32.20, -102.599, 32.201),
                               (640, 640)) is None


def test_None_geometry_is_also_None():
    assert _polygon_pixel_bbox(None, (640, 640)) is None


@pytest.mark.parametrize("hw", [(640, 640), (512, 640), (64, 64), (8, 8)])
def test_no_array_shape_produces_a_window(hw):
    assert _polygon_pixel_bbox(_poly(-102.6, 32.0, -102.4, 32.2), hw) is None


def test_THREE_DIFFERENT_POLYGONS_DO_NOT_SHARE_A_WINDOW():
    """The precise defect: wildly different geometry, one identical bbox.

    Before the fix these three all returned (240, 240, 400, 400).
    """
    boxes = {
        _polygon_pixel_bbox(_poly(-102.60, 32.20, -102.599, 32.201), (640, 640)),
        _polygon_pixel_bbox(_poly(-102.40, 32.00, -102.399, 32.001), (640, 640)),
        _polygon_pixel_bbox(_poly(-102.60, 32.00, -102.40, 32.20), (640, 640)),
    }
    assert boxes == {None}, (
        "distinct components must not resolve to one shared pixel window; "
        "got %r" % (boxes,))


def test_the_centre_of_the_frame_is_not_returned_for_any_input():
    """Pins the specific wrong answer, so a 'helpful' fallback fails loudly.

    Restoring a centre-of-frame default is the tempting fix when temperatures
    stop appearing. The value that made the old version dangerous was not its
    imprecision — it was that it ALWAYS returned something, so nothing
    downstream could tell "we could not locate this component" from "we
    located it and it is cool".
    """
    for hw in ((640, 640), (480, 640)):
        h, w = hw
        centre_box = (h // 2 - max(8, min(h, w) // 8),
                      w // 2 - max(8, min(h, w) // 8),
                      h // 2 + max(8, min(h, w) // 8),
                      w // 2 + max(8, min(h, w) // 8))
        got = _polygon_pixel_bbox(_poly(-102.6, 32.0, -102.4, 32.2), hw)
        assert got != centre_box
        assert got is None


def test_an_off_centre_fault_is_the_case_that_matters():
    """Documents the arithmetic of the miss, so it is not repeated.

    A 65 K fault placed at the frame centre lands inside the window the old
    code always read, and reports correctly. The same fault in a corner
    reported 27.0 °C against a 25.0 °C ambient — i.e. ambient.
    """
    h = w = 640
    half = max(8, min(h, w) // 8)
    old_window_rows = range(h // 2 - half, h // 2 + half)

    at_centre_rows = range(308, 332)          # my original probe's fault
    off_centre_rows = range(40, 64)           # a corner fault

    assert all(r in old_window_rows for r in at_centre_rows), (
        "the original probe's fault was inside the always-read window, which "
        "is why it could not fail")
    assert not any(r in old_window_rows for r in off_centre_rows)
