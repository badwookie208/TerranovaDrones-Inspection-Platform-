"""Mode 2 is reachable, and it is not "barely fires by construction".

⛔ `is_ground_crop`'s docstring asserted, as one of three reasons the
gate cannot carry a delete decision:

    "`_GROUND_FOOTPRINT_FRAC` is 0.5 against a median observed signal of 0.019
     — 26x the signal — so mode 2 barely fires by construction."

Measured 2026-09-05 over 2,000 block-087 detections, by recomputing MODE 1 from
the saved RGB crops (registration-free, so reproducible from disk) and
comparing against the recorded `rgb_gate_hint`: **mode 2 accounts for 65.5% of
all firings.** It is the dominant path. An independent review got 67.4% on a
different sample.

That claim mattered because mode 2 is the REGISTRATION-DEPENDENT path — it
indexes the RGB crop by the THERMAL footprint — so "mode 2 barely fires" was
being used to argue registration does not matter to this gate. It does.

This file pins the structural half: a crop where mode 1 cannot fire and mode 2
does. If someone reasserts "barely fires by construction", this fails.
"""
from __future__ import annotations

import cv2
import numpy as np

from ml.inference.solar.thermal.crop_thumbnails import (
    _GROUND_FOOTPRINT_FRAC,
    _GROUND_WHOLE_CROP_FRAC,
    is_ground_crop,
)

_N = 256


def _hsv_fill(h, s, v, shape):
    img = np.zeros((*shape, 3), np.uint8)
    img[..., 0], img[..., 1], img[..., 2] = h, s, v
    return cv2.cvtColor(img, cv2.COLOR_HSV2BGR)


def _panel_with_dirt_corner():
    """RGB: dark blue panel everywhere, tan dirt in one corner only."""
    bgr = _hsv_fill(110, 120, 60, (_N, _N))          # blue-ish, low value: not dirt
    corner = _hsv_fill(20, 140, 180, (60, 60))       # hue 20, sat/val well over
    bgr[:60, :60] = corner
    return bgr


def test_mode_2_FIRES_where_mode_1_cannot():
    """🔴 The structural refutation. The dirt is in a corner, so the
    centre region mode 1 reads is clean panel — mode 1 cannot fire. The thermal
    footprint sits on that corner, so mode 2 does.

    "Barely fires BY CONSTRUCTION" is a claim about reachability, and this is a
    counter-example to it.
    """
    bgr = _panel_with_dirt_corner()
    thermal = np.full((_N, _N), 40.0, np.float32)
    thermal[:60, :60] = 70.0                          # the hot region IS the dirt

    assert is_ground_crop(thermal, bgr, 70.0, fabricated=None) is True

    # ...and mode 1 alone would not have: pass no peak, so mode 2 is unreachable.
    assert is_ground_crop(thermal, bgr, None, fabricated=None) is False


def test_the_footprint_threshold_is_reachable_at_all():
    """⚠️ The retracted claim said the constant sits 26x above the
    observed signal. Whatever that figure was, the statistic it bounds runs to
    1.0 when the footprint lands wholly on dirt — the threshold is inside the
    range, not above it."""
    assert 0.0 < _GROUND_FOOTPRINT_FRAC <= 1.0
    assert 0.0 < _GROUND_WHOLE_CROP_FRAC <= 1.0

    bgr = _hsv_fill(20, 140, 180, (_N, _N))           # all dirt
    thermal = np.full((_N, _N), 40.0, np.float32)
    thermal[100:150, 100:150] = 70.0
    # footprint entirely on dirt -> dirt[foot].mean() == 1.0, far over 0.5
    assert is_ground_crop(thermal, bgr, 70.0, fabricated=None) is True


def test_a_clean_panel_does_not_fire_either_mode():
    """The control. Without it the two tests above would pass on a gate that
    returns True unconditionally."""
    bgr = _hsv_fill(110, 120, 60, (_N, _N))
    thermal = np.full((_N, _N), 40.0, np.float32)
    thermal[100:150, 100:150] = 70.0
    assert is_ground_crop(thermal, bgr, 70.0, fabricated=None) is False


def test_an_all_INVENTED_footprint_does_not_claim_ground():
    """⚠️ Invented pixels must not be counted as dirt. `BORDER_REPLICATE`
    smears the border ring outward, and the docstring's own numbers put dirt at
    30.7% in that ring against 7.4% in the centre — so a gate that votes on
    fabricated content would find ground wherever the warp ran off the frame."""
    bgr = _hsv_fill(20, 140, 180, (_N, _N))
    thermal = np.full((_N, _N), 40.0, np.float32)
    thermal[100:150, 100:150] = 70.0
    fabricated = np.ones((_N, _N), bool)
    assert is_ground_crop(thermal, bgr, 70.0, fabricated=fabricated) is False
