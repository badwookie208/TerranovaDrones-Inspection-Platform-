from __future__ import annotations

"""Per-site module DIMENSIONS driving the crop geometry.

Distinct from `test_module_width_per_site.py`, which covers the clustering
TOLERANCE floor. These two constants look interchangeable and are not:

  tnv.cluster.MODULE_WIDTH_M   -> a distance threshold. Wrong value = wrong
                                  merge radius. Recoverable.
  module_crops.MODULE_SHORT_M  -> with MODULE_LONG_M, the RATIO that subdivides
                                  a row into modules. Wrong value = different
                                  module INDICES = `module_id` changes = the
                                  review queue's adjudications re-key to
                                  DIFFERENT MODULES, silently.

🔴 Measured 2026-08-18: 2.278 vs 2.28 — a 0.088% ratio change — re-indexed
modules on 1 of 60 block-087 frames. That is why block 087's site.toml was
aligned to 2.28 before this was wired up, and why the guard below exists.
"""

import numpy as np
import pytest

from ml.inference.solar.thermal.module_crops import (
    MODULE_LONG_M,
    MODULE_SHORT_M,
    _dims,
    crop_gsd_m_per_px,
    derive_pitch_px,
    module_crops_from_mask,
)
from tnv.detect import _module_dims_from_cfg


# --------------------------------------------------------------------------
# Resolving
# --------------------------------------------------------------------------

def test_absent_dims_fall_back_to_the_platform_constants():
    """The regression guard: a site with no [array] must behave exactly as
    before, or every existing corpus re-keys."""
    assert _dims(None) == (MODULE_SHORT_M, MODULE_LONG_M)


def test_a_site_can_state_its_own_dims():
    assert _dims((1.0, 2.0)) == (1.0, 2.0)


@pytest.mark.parametrize("bad", [(0.0, 2.0), (1.0, 0.0), (-1.0, 2.0), (1.0, -2.0), (0, 0)])
def test_degenerate_dims_fall_back_rather_than_divide_by_zero(bad):
    """A zero long-side makes the pitch ratio a ZeroDivisionError deep inside the
    crop loop; a negative one makes it nonsense. Both are worse than the
    default."""
    assert _dims(bad) == (MODULE_SHORT_M, MODULE_LONG_M)


def test_the_config_reader_extracts_both_dims():
    cfg = {"array": {"module_width_m": 1.13, "module_length_m": 2.28}}
    assert _module_dims_from_cfg(cfg) == (1.13, 2.28)


@pytest.mark.parametrize("arr", [
    {},                                                   # no [array]
    {"module_width_m": 1.13},                             # length missing
    {"module_length_m": 2.28},                            # width missing
    {"module_width_m": 0, "module_length_m": 2.28},       # zero
    {"module_width_m": True, "module_length_m": 2.28},    # TOML true is an int
])
def test_an_incomplete_or_bogus_array_section_yields_None(arr):
    assert _module_dims_from_cfg({"array": arr}) is None


def test_a_missing_array_section_yields_None():
    assert _module_dims_from_cfg({"site": {"short_id": "s"}}) is None


# --------------------------------------------------------------------------
# What the ratio actually does
# --------------------------------------------------------------------------

def _rects(depth_px=54.0, n=3):
    return [((100.0, 100.0 + i * 200), (600.0, depth_px), 0.0) for i in range(n)]


def test_the_pitch_comes_from_the_RATIO_not_the_absolute_size():
    """Scale-invariance is the point of the ratio formula — doubling both sides
    is the same module shape and must give the same pitch."""
    a = derive_pitch_px(_rects(), (1.13, 2.28))
    b = derive_pitch_px(_rects(), (2.26, 4.56))
    assert a == pytest.approx(b)


def test_a_different_RATIO_changes_the_pitch():
    narrow = derive_pitch_px(_rects(), (1.13, 2.28))
    wide = derive_pitch_px(_rects(), (1.60, 2.28))
    assert wide > narrow


def test_the_0_088_percent_ratio_change_that_re_indexed_a_real_frame():
    """🔴 The specific pair that moved module_key on 1 of 60 block-087 frames.
    Pins that the pitch is genuinely sensitive at this scale, so nobody edits
    site.toml's module_length_m for a site with adjudications thinking 2 mm is
    cosmetic."""
    a = derive_pitch_px(_rects(), (1.13, 2.28))
    b = derive_pitch_px(_rects(), (1.13, 2.278))
    assert a != b


def test_crop_gsd_uses_the_ABSOLUTE_size_not_the_ratio():
    """The other consumer, and it has opposite semantics: the crop's ground
    sample distance is an area, so doubling both sides must change it."""
    a = crop_gsd_m_per_px((256, 256), (1.13, 2.28))
    b = crop_gsd_m_per_px((256, 256), (2.26, 4.56))
    assert b == pytest.approx(2 * a)


def test_crop_gsd_defaults_to_the_constants():
    assert crop_gsd_m_per_px((256, 256)) == pytest.approx(
        crop_gsd_m_per_px((256, 256), (MODULE_SHORT_M, MODULE_LONG_M)))


# --------------------------------------------------------------------------
# End to end through the crop builder
# --------------------------------------------------------------------------

def _row_mask(h=200, w=640, depth=54):
    m = np.zeros((h, w), np.float32)
    for y in (40, 140):
        m[y:y + depth, 20:w - 20] = 1.0
    return m


def test_module_crops_are_unchanged_when_dims_are_omitted():
    """🔑 The guard the whole change rests on. Passing None must reproduce the
    platform constants EXACTLY, or every site with existing adjudications
    re-keys the moment this ships."""
    mask = _row_mask()
    a = [c.module_key for c in module_crops_from_mask(mask, gsd_m_per_px=0.03)]
    b = [c.module_key for c in module_crops_from_mask(
        mask, gsd_m_per_px=0.03, module_dims=(MODULE_SHORT_M, MODULE_LONG_M))]
    assert a == b and len(a) > 0


def test_a_different_ratio_changes_the_module_keys():
    """The complement — proving the parameter is actually reaching the pitch and
    the test above is not passing because nothing is wired."""
    mask = _row_mask()
    a = [c.module_key for c in module_crops_from_mask(mask, gsd_m_per_px=0.03)]
    b = [c.module_key for c in module_crops_from_mask(
        mask, gsd_m_per_px=0.03, module_dims=(1.90, 2.28))]
    assert a != b
