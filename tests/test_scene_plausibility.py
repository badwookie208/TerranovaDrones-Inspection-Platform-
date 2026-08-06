from __future__ import annotations

"""The reflected-temperature input shifts every absolute °C, and checking the INPUT
has missed every real failure.

The existing gate flags only the factory default (25 °C ± 0.5). Both incidents this
platform has actually had slipped it, because neither value is special — what is
wrong is the SCENE they produce:

| run       | Trefl  | resulting scene            | verdict                      |
|-----------|--------|----------------------------|------------------------------|
| block 85  | 0.0    | p01 50.9, p50 68.2 °C      | 15-23 K too hot; p01 above   |
|           |        |                            | ambient — impossible         |
| block 072 | 77.0   | p01 -17.9, p50 6.2 °C      | midday median 27.7 K BELOW   |
|           |        |                            | ambient — impossible         |
| block 072 | 33.9   | p50 56.1, p99 69.2 °C      | matches NOCT 55-65 °C        |

Both were caught by a human reading the distribution. `check_scene_plausibility`
asks that question in code. These tests use the REAL measured numbers, so they fail
if the thresholds ever drift past the failures they were derived from.
"""

import numpy as np
import pytest

from thermography.extract.solar.quality import (
    BLOCKING_FLAGS,
    SCENE_P01_MAX_ABOVE_AMBIENT_K,
    SCENE_P50_MAX_BELOW_AMBIENT_K,
    check_scene_plausibility,
)

BLOCK85_AMBIENT_C = 37.0        # ~35-40 recorded for that flight
BLOCK072_AMBIENT_C = 33.9       # measured, and the value the run finally used


def _scene(p01: float, p50: float, n: int = 10_000) -> np.ndarray:
    """A frame whose 1st percentile and median are the given values.

    ⚠️ 5% of the pixels sit at the low value, not 1%. With exactly 1%,
    ``np.percentile(a, 1)`` lands on the boundary between the two blocks and
    INTERPOLATES to the high value — so a fixture asking for "p01 = 28.1" actually
    produced 48.0 and two tests failed against correct code. The fixture must
    bracket the percentile it claims to set.
    """
    arr = np.full(n, p50, dtype="float32")
    arr[: n // 20] = p01
    scene = arr.reshape(100, -1)
    # Assert the fixture is what it says it is, so a future edit cannot quietly
    # reintroduce the same off-by-a-boundary error.
    assert abs(float(np.percentile(scene, 1)) - p01) < 0.01, "fixture p01 is wrong"
    assert abs(float(np.percentile(scene, 50)) - p50) < 0.01, "fixture p50 is wrong"
    return scene


def test_block85_trefl_zero_is_caught():
    """🔴 THE FAILURE THAT SHIPPED. 0.0 is 25 K from the factory default, so the
    input check passed it and a whole block was processed 15-23 K too hot."""
    assert check_scene_plausibility(
        _scene(50.9, 68.2), BLOCK85_AMBIENT_C) == "scene_temps_implausible"


def test_block072_trefl_77_is_caught():
    """The opposite direction: a real instrument reading of the wrong thing."""
    assert check_scene_plausibility(
        _scene(-17.9, 6.2), BLOCK072_AMBIENT_C) == "scene_temps_implausible"


def test_the_good_block072_run_passes():
    """🔴 THE OTHER HALF. A gate that blocks everything looks like it works."""
    assert check_scene_plausibility(_scene(30.0, 56.1), BLOCK072_AMBIENT_C) is None


def test_a_plausible_block85_reprocess_passes():
    """Trefl 45 put block 85 in the plausible West Texas band; it must not flag."""
    assert check_scene_plausibility(_scene(28.1, 48.0), BLOCK85_AMBIENT_C) is None


def test_unknown_ambient_declines_to_judge():
    """Without a reference this cannot decide, and inventing an absolute band would
    re-introduce the site-specific constant the check exists to avoid."""
    assert check_scene_plausibility(_scene(50.9, 68.2), None) is None


@pytest.mark.parametrize("arr", [None, np.array([]), np.full(16, np.nan)])
def test_degenerate_input_declines_rather_than_crashes(arr):
    assert check_scene_plausibility(arr, 33.9) is None


def test_the_flag_blocks_publication():
    """An impossible scene shifts every °C, so severity, the punch list and the
    dollar figures are all built on numbers that cannot be true."""
    assert "scene_temps_implausible" in BLOCKING_FLAGS


def test_thresholds_have_margin_over_the_real_failures():
    """Pins the derivation: each threshold sits well inside the failure it was cut
    from, so a later 'tidy' round number cannot silently re-admit it."""
    # block 85: p01 sat ~13.9 K above ambient
    assert 50.9 - BLOCK85_AMBIENT_C > SCENE_P01_MAX_ABOVE_AMBIENT_K
    # block 072 @ 77: median sat 27.7 K below ambient
    assert BLOCK072_AMBIENT_C - 6.2 > SCENE_P50_MAX_BELOW_AMBIENT_K
    # and the good runs sit inside both
    assert 30.0 - BLOCK072_AMBIENT_C < SCENE_P01_MAX_ABOVE_AMBIENT_K
    assert BLOCK072_AMBIENT_C - 56.1 < SCENE_P50_MAX_BELOW_AMBIENT_K
