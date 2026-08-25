from __future__ import annotations

"""Tests for per-detection crop thumbnails (review-queue adjudication images)."""

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from ml.inference.solar.thermal.crop_thumbnails import (
    THUMBNAIL_SUBDIR,
    _map_thermal_pt_to_visible,
    is_ground_crop,
    is_specular_reflection,
    resolve_visible_frame,
    save_rgb_crop,
    save_thermal_crop,
    warp_visible_to_crop,
)


def _localised_glint(peak=85.0, base=45.0, size=20, at=(120, 120)):
    """A REALISTIC glint: small, much hotter, near-white, on a dark module.

    ⚠️ Replaces the uniform-bright fixtures these tests used to rely on. A crop
    that is bright everywhere is the DEGENERATE case — "all-white is glint" is
    indistinguishable from "everything is bright", and the gate now correctly
    refuses it. A specular highlight is a LOCAL excess.
    """
    y, x = at
    t = np.full((256, 256), base, dtype="float32")
    t[y:y + size, x:x + size] = peak
    rgb = np.full((256, 256, 3), (55, 45, 40), dtype="uint8")
    rgb[y:y + size, x:x + size] = 255
    return t, rgb, peak

def test_save_thermal_crop_writes_png_and_returns_rel_path(tmp_path):
    arr = (np.random.rand(256, 256).astype("float32") * 30) + 20  # °C-ish
    rel = save_thermal_crop(arr, tmp_path, "abc123")
    assert rel == f"{THUMBNAIL_SUBDIR}/abc123_thermal.png"
    assert (tmp_path / "abc123_thermal.png").is_file()


def test_thermal_crop_handles_flat_array(tmp_path):
    # A uniform crop (hi-lo ~ 0) must not divide-by-zero / crash.
    arr = np.full((256, 256), 42.0, dtype="float32")
    assert save_thermal_crop(arr, tmp_path, "flat") is not None


def test_map_center_maps_to_visible_center():
    vx, vy = _map_thermal_pt_to_visible(320, 256, (512, 640), (3000, 4000))
    assert abs(vx - 2000) < 1 and abs(vy - 1500) < 1


def test_map_thermal_corner_stays_inside_visible():
    # The thermal FOV is narrower than the visible, so a thermal corner maps to a
    # centred sub-region, not the visible frame's own corner.
    vx, vy = _map_thermal_pt_to_visible(640, 512, (512, 640), (3000, 4000))
    assert 2000 < vx < 4000
    assert 1500 < vy < 3000


def test_save_rgb_crop_writes_png(tmp_path):
    vis = (np.random.rand(3000, 4000, 3) * 255).astype("uint8")
    box = [(100.0, 100.0), (100.0, 150.0), (150.0, 150.0), (150.0, 100.0)]
    rel = save_rgb_crop(vis, box, tmp_path, "abc123", (512, 640))
    assert rel == f"{THUMBNAIL_SUBDIR}/abc123_rgb.png"
    assert (tmp_path / "abc123_rgb.png").is_file()


def test_save_rgb_crop_none_without_visible(tmp_path):
    box = [(0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0)]
    assert save_rgb_crop(None, box, tmp_path, "x", (512, 640)) is None


def test_resolve_visible_frame_none_without_raw_paths():
    assert resolve_visible_frame({}) is None
    assert resolve_visible_frame({"raw_paths": []}) is None
    assert resolve_visible_frame({"raw_paths": ["/nope/DJI_0001_T.JPG"]}) is None


def test_resolve_visible_frame_finds_sibling_v_frame(tmp_path):
    # A real _V sibling next to the _T path is loaded.
    v = tmp_path / "DJI_0001_V.JPG"
    cv2.imwrite(str(v), (np.random.rand(64, 64, 3) * 255).astype("uint8"))
    img = resolve_visible_frame({"raw_paths": [str(tmp_path / "DJI_0001_T.JPG")]})
    assert img is not None
    assert img.shape[:2] == (64, 64)


# --- reflection / glint discriminator -------------------------------------

def _hot(): return np.full((256, 256), 80.0, dtype="float32")


def test_a_hot_peak_alone_is_NOT_glint_without_RGB_corroboration():
    """⛔ The `>85 °C ⇒ glint outright` rail was REMOVED 2026-08-25.

    85 °C is not a ceiling for silicon — a reverse-biased hot-spotted cell runs
    far hotter, so the rail preferentially suppressed the most SEVERE findings.
    Measured: the 55 detections above it had median |ΔT| 7.09 K against a
    population p99 of 21.41 K, and none were in the top 1% by ΔT.

    With no visible crop there is no corroboration, so the detection is KEPT."""
    assert is_specular_reflection(_hot(), None, 120.0, fabricated=None) is False


# ⛔ Two tests removed 2026-08-25: `test_below_min_peak_is_not_glint` and
# `test_no_visible_below_rail_is_not_glint`. Both named the rails that no longer
# exist, and both had come to pass ONLY via the `visible_crop_bgr is None` early
# return — making them duplicates of `test_no_visible_crop_means_KEEP_not_suppress`
# under names asserting removed behaviour. They passed unchanged through the rail
# removal, and that non-failure read as compatibility when it was coincidence.


def test_white_specular_rgb_under_hot_footprint_is_glint():
    # Localised, not a uniformly-white crop: an all-white crop is the degenerate
    # case and the gate now correctly refuses it (see the uniform-bright test).
    t, rgb, peak = _localised_glint()
    assert is_specular_reflection(t, rgb, peak, fabricated=None) is True


def test_dark_module_rgb_under_hot_footprint_is_not_glint():
    vis = np.full((256, 256, 3), 40, dtype="uint8")  # dark module
    assert is_specular_reflection(_hot(), vis, 80.0, fabricated=None) is False


def test_warp_visible_to_crop_shape_and_none():
    vis = (np.random.rand(3000, 4000, 3) * 255).astype("uint8")
    box = [(100.0, 100.0), (100.0, 150.0), (150.0, 150.0), (150.0, 100.0)]
    crop = warp_visible_to_crop(vis, box, (512, 640))
    assert crop is not None and crop.shape == (256, 256, 3)
    assert warp_visible_to_crop(None, box, (512, 640)) is None


# --- ground / bare-desert discriminator -----------------------------------

def _dirt(): return np.full((256, 256, 3), (90, 140, 180), dtype="uint8")   # tan/brown BGR
def _glass(): return np.full((256, 256, 3), (55, 45, 40), dtype="uint8")     # dark glass BGR


def test_whole_dirt_crop_is_ground():
    assert is_ground_crop(_hot(), _dirt(), 80.0, fabricated=None) is True


def test_dark_glass_crop_not_ground_even_when_hot():
    # RGB colour is temperature-independent — a hot module stays dark glass.
    assert is_ground_crop(_hot(), _glass(), 80.0, fabricated=None) is False


def test_no_visible_fails_open():
    assert is_ground_crop(_hot(), None, 80.0, fabricated=None) is False


def test_hot_footprint_on_dirt_patch_is_ground():
    vis = _glass().copy()          # mostly glass
    vis[100:150, 100:150] = (90, 140, 180)   # a dirt patch (central region)
    t = np.full((256, 256), 30.0, dtype="float32")
    t[100:150, 100:150] = 80.0     # the hot footprint sits on the dirt patch
    assert is_ground_crop(t, vis, 80.0, fabricated=None) is True


def test_hot_footprint_on_EDGE_dirt_is_ground():
    """The real-world case, and the one the gate used to miss.

    A module box that is not tight swallows a band of inter-row dirt along one
    EDGE, and that band is the hottest thing in the crop. Measured on block 85:
    dirt is 30.7% of the border ring vs 7.4% of the centre, and 51% of peak
    pixels sit in the outer 15%.

    The gate previously sliced the centre 18-82% while thresholding against the
    WHOLE crop's peak, so a footprint out at the edge fell entirely outside the
    tested region, `foot.sum() >= 4` failed, and the crop was passed as
    not-ground with no test actually applied -- for 21.2% of real crops. The
    pre-existing footprint test above uses a CENTRAL patch, so it never
    exercised this.
    """
    vis = _glass().copy()
    vis[:34, :] = (90, 140, 180)              # dirt band along the top edge
    t = np.full((256, 256), 30.0, dtype="float32")
    t[:34, :] = 80.0                          # ...and it is the hot region
    assert is_ground_crop(t, vis, 80.0, fabricated=None) is True


def test_edge_dirt_sliver_does_not_condemn_a_module_hot_in_the_middle():
    """The other direction, which the centre slice was protecting against.

    Every legitimate module box clips a sliver of row gap at its edges. That must
    NOT make a module with a genuine central hotspot read as ground, or widening
    the footprint test would just trade false positives for false negatives.
    """
    vis = _glass().copy()
    vis[:26, :] = (90, 140, 180)              # thin dirt sliver at the edge
    t = np.full((256, 256), 30.0, dtype="float32")
    t[110:140, 110:140] = 80.0                # real hotspot, on the glass
    assert is_ground_crop(t, vis, 80.0, fabricated=None) is False


def test_mode1_still_judges_the_whole_crop_from_its_centre():
    """Mode 1 ("the whole crop is dirt") keeps reading the CENTRE deliberately:
    judging the whole-crop dirt fraction from the edges would condemn every
    module whose box clips a row gap."""
    vis = _glass().copy()
    vis[:60, :] = (90, 140, 180)              # ~47% of the crop is edge dirt
    vis[-60:, :] = (90, 140, 180)
    t = np.full((256, 256), 30.0, dtype="float32")   # nothing hot anywhere
    assert is_ground_crop(t, vis, 30.0, fabricated=None) is False


# --- inter-row SHADOW band (2026-08-02) ------------------------------------
# `_GROUND_VAL_MIN = 100` made the gate blind to ground lying in the row shadow:
# 32.6% of real ground pixels are too dark to qualify, and 9.2% of crops verified
# to hold no panel at all survived because of it. A second, dimmer band with the
# SAME hue window closes that, and was earned on two controls (ground-crop
# rejection 90.8% -> 97.2%; panel-crop rejection 0.5% -> 0.5%, unchanged).


def _shadowed_dirt():
    """Tan/brown dirt in shade: same hue as _dirt(), roughly half the brightness."""
    import cv2

    hsv = np.zeros((256, 256, 3), dtype="uint8")
    hsv[..., 0], hsv[..., 1], hsv[..., 2] = 20, 60, 60   # H tan, S/V dim
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)


def _shadowed_glass():
    """Module glass in shade — blue-grey hue, same brightness as shadowed dirt.

    This is the control that stops the shadow band from being a blanket relaxation
    of the V floor: it is exactly as DARK as the dirt above and must still pass.
    """
    import cv2

    hsv = np.zeros((256, 256, 3), dtype="uint8")
    hsv[..., 0], hsv[..., 1], hsv[..., 2] = 110, 60, 60  # H blue, same S/V
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)


def test_shadowed_dirt_crop_is_ground():
    """The blind spot itself: dirt too dark for the sunlit band is still dirt."""
    assert is_ground_crop(_hot(), _shadowed_dirt(), 80.0, fabricated=None) is True


def test_shadowed_glass_is_NOT_ground():
    """The cost side. A rejected module is an UN-INSPECTED module — it emits no
    detection and cannot appear in any count of what went wrong, so the shadow band
    must not swallow dark glass at the same brightness."""
    assert is_ground_crop(_hot(), _shadowed_glass(), 80.0, fabricated=None) is False


def test_shadow_band_stops_short_of_black():
    """Hue is meaningless in a near-black pixel, so the band has a floor."""
    import cv2

    hsv = np.zeros((256, 256, 3), dtype="uint8")
    hsv[..., 0], hsv[..., 1], hsv[..., 2] = 20, 60, 10   # right hue, essentially black
    almost_black = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    assert is_ground_crop(_hot(), almost_black, 80.0, fabricated=None) is False


def test_sunlit_dirt_still_ground_after_shadow_band():
    """Regression: the pre-existing sunlit path is untouched."""
    assert is_ground_crop(_hot(), _dirt(), 80.0, fabricated=None) is True


# --------------------------------------------------------------------------- #
# Invented pixels must not vote in the false-positive gates
#
# `crop_to_array` warps with BORDER_REPLICATE, so a module box hanging off the
# frame comes back with the last real row/column smeared across the gap. Measured
# on 70 real block087 frames (1605 modules): that smear inflated the hot footprint
# up to 13.3x and flipped two gate verdicts, one of which SUPPRESSED a real defect
# by calling it glint.
# --------------------------------------------------------------------------- #

def _edge_mask(cols: int = 40) -> np.ndarray:
    """True over the right-hand `cols` columns — the shape a real overhang makes."""
    m = np.zeros((256, 256), dtype=bool)
    m[:, -cols:] = True
    return m


def _thermal_hot_only_where(mask: np.ndarray, hot: float = 80.0,
                            cool: float = 70.0) -> np.ndarray:
    t = np.full((256, 256), cool, dtype="float32")
    t[mask] = hot
    return t


def test_a_glint_verdict_carried_entirely_by_invented_pixels_is_refused():
    fab = _edge_mask()
    # The ONLY near-peak pixels are the fabricated ones, and they read as a
    # textbook specular highlight (near-white, saturation collapsed).
    thermal = _thermal_hot_only_where(fab)
    vis = _glass().copy()
    vis[fab] = (255, 255, 255)

    assert is_specular_reflection(thermal, vis, 80.0, fabricated=None) is True
    assert is_specular_reflection(thermal, vis, 80.0, fabricated=fab) is False


def test_a_real_glint_is_still_caught_when_part_of_the_crop_is_fabricated():
    """The gate must not become blind just because a mask was supplied."""
    fab = _edge_mask(32)
    # A localised glint away from the fabricated edge band. (Was a uniformly hot
    # crop with half the RGB white — both now correctly refused as degenerate.)
    thermal, vis, peak = _localised_glint(at=(120, 120))
    assert is_specular_reflection(thermal, vis, peak, fabricated=fab) is True


def test_a_ground_verdict_carried_entirely_by_invented_pixels_is_refused():
    fab = _edge_mask()
    thermal = _thermal_hot_only_where(fab)
    vis = _glass().copy()
    vis[fab] = (90, 140, 180)             # tan dirt, but invented

    assert is_ground_crop(thermal, vis, 80.0, fabricated=None) is True
    assert is_ground_crop(thermal, vis, 80.0, fabricated=fab) is False


def test_real_dirt_is_still_ground_when_part_of_the_crop_is_fabricated():
    fab = _edge_mask(32)
    assert is_ground_crop(_hot(), _dirt(), 80.0, fabricated=fab) is True


def test_an_entirely_fabricated_crop_keeps_the_detection_rather_than_guessing():
    """Nothing real to judge => neither gate may claim the detection is an
    artifact. Matches both gates' documented fail-open posture."""
    fab = np.ones((256, 256), dtype=bool)
    assert is_specular_reflection(_hot(), _glass(), 80.0, fabricated=fab) is False
    assert is_ground_crop(_hot(), _dirt(), 80.0, fabricated=fab) is False


def test_a_mismatched_mask_is_ignored_rather_than_crashing():
    """A wrong-shaped mask must not take the gates down mid-flight.

    Uses a genuinely specular RGB crop, since the `>85 °C` shortcut that this
    test previously leaned on has been removed — the gate now has to reach the
    RGB comparison for the mask to matter at all."""
    bad = np.ones((64, 64), dtype=bool)
    thermal, vis, peak = _localised_glint()
    assert is_specular_reflection(thermal, vis, peak, fabricated=bad) is True
    assert is_ground_crop(_hot(), _dirt(), 80.0, fabricated=bad) is True


# --------------------------------------------------------------------------- #
# The specular gate is RELATIVE (2026-08-25)
#
# Both absolute rails are gone: `>85 °C ⇒ glint` and `<75 °C ⇒ never test`.
# The gate now runs on every detection with a visible crop, and the footprint is
# defined against the crop's OWN maximum so the NUC sawtooth cancels.
# --------------------------------------------------------------------------- #

def _specular_rgb():
    return np.full((256, 256, 3), 255, dtype="uint8")


def test_a_COOL_glint_is_now_caught():
    """🔴 The bug the `<75 °C` rail caused. A specular reflection on a cool
    module — or on any site whose ambient is lower than Permian in August —
    was never tested at all. On a 25 °C-ambient site the gate did not execute
    on 99.9% of detections."""
    t, rgb, peak = _localised_glint(peak=32.0, base=20.0)
    assert is_specular_reflection(t, rgb, peak, fabricated=None) is True


def test_a_uniform_scale_shift_does_not_change_the_verdict():
    """The NUC sawtooth is a rigid offset of 8.75-12.73 K. Because the footprint
    is taken against the crop's own maximum, shifting the whole crop must not
    move the answer — that is what makes this gate drift-immune."""
    t, rgb, peak = _localised_glint()
    for shift in (-12.73, -6.5, 0.0, +6.5, +12.73):
        # Crop AND peak move together, exactly as a rigid per-frame offset does.
        assert is_specular_reflection(t + shift, rgb, peak + shift,
                                      fabricated=None) is True
        assert is_specular_reflection(t + shift, _glass(), peak + shift,
                                      fabricated=None) is False


def test_the_verdict_is_invariant_to_a_RIGID_SHIFT_not_to_the_peak_itself():
    """⚠️ Rewritten after review. The old version asserted `peak_temp_c` may not
    be USED at all — which is the wrong invariant, and enshrining it is what led
    to anchoring on the crop maximum and deleting real defects.

    `peak_temp_c` is a legitimate RELATIVE anchor: it comes from the same frame,
    so a rigid offset cancels. What must hold is INVARIANCE UNDER A SHIFT, not
    ignorance of the value."""
    t, rgb, peak = _localised_glint()
    for shift in (-12.73, 0.0, +12.73):
        assert is_specular_reflection(t + shift, rgb, peak + shift,
                                      fabricated=None) is True
    # And a peak that does NOT correspond to the crop is not a licence to
    # suppress: an anchor far above everything leaves an empty footprint.
    assert is_specular_reflection(t, rgb, 500.0, fabricated=None) is False


def test_a_hot_module_with_dark_glass_is_kept_however_hot():
    """The severest real faults are the hottest. Nothing about being hot may
    suppress a finding on its own."""
    for peak in (85.0, 120.0, 200.0):
        blazing = np.full((256, 256), peak, dtype="float32")
        assert is_specular_reflection(blazing, _glass(), peak, fabricated=None) is False


def test_no_visible_crop_means_KEEP_not_suppress():
    assert is_specular_reflection(_hot(), None, 120.0, fabricated=None) is False


def test_the_footprint_must_be_the_HOT_REGION_not_the_whole_crop():
    """🔴 Distinguishes a real footprint from one widened to swallow everything.

    A small specular spot on an otherwise dark module: the hot pixels sit on the
    white patch, everything else is dark glass. Judged on the footprint it is
    glint; judged on the whole crop the white patch is a minority and the verdict
    flips. A band wide enough to include the entire crop is not a footprint.
    """
    thermal = np.full((256, 256), 45.0, dtype="float32")
    thermal[100:120, 100:120] = 80.0          # a 20x20 hot spot
    rgb = np.full((256, 256, 3), (55, 45, 40), dtype="uint8")   # dark glass
    rgb[100:120, 100:120] = 255                                  # white exactly there

    assert is_specular_reflection(thermal, rgb, 80.0, fabricated=None) is True


def test_a_hot_region_NOT_co_located_with_the_white_patch_is_kept():
    """The converse: a hot spot somewhere dark, with a bright patch elsewhere,
    is a real defect beside a reflection — not a reflection."""
    thermal = np.full((256, 256), 45.0, dtype="float32")
    thermal[100:120, 100:120] = 80.0          # hot here
    rgb = np.full((256, 256, 3), (55, 45, 40), dtype="uint8")
    rgb[200:230, 200:230] = 255                # white somewhere else entirely

    assert is_specular_reflection(thermal, rgb, 80.0, fabricated=None) is False


# --------------------------------------------------------------------------- #
# Regressions caught in review, 2026-08-25 — written BEFORE the fix
# --------------------------------------------------------------------------- #

def test_a_small_glint_must_not_delete_a_large_real_defect():
    """🔴 The regression the `nanmax` anchor introduced.

    `peak_temp_c` is the max over the DETECTED REGION (`hotspot_unet` computes
    `temp_array[sub_mask].max()`); `nanmax` is the max over the WHOLE CROP. With
    the crop max as anchor, any small bright-and-hotter spot captures the
    footprint and the real defect beside it is never examined. Measured: a 4 px
    glint suppressed a 3,600 px 20 K defect.
    """
    t = np.full((256, 256), 45.0, dtype="float32")
    t[50:110, 50:110] = 65.0                      # 3600 px, 20 K real defect
    t[200:202, 200:202] = 90.0                    # 4 px hotter glint elsewhere
    rgb = np.full((256, 256, 3), (55, 45, 40), dtype="uint8")
    rgb[200:202, 200:202] = 255

    assert is_specular_reflection(t, rgb, 65.0, fabricated=None) is False


def test_a_bird_dropping_is_currently_INDISTINGUISHABLE_from_glint():
    """🔴 A KNOWN LIMITATION, recorded rather than papered over.

    A bird dropping — a localized white deposit over a warm spot — is a
    reportable IEC soiling anomaly, and this gate suppresses it as `reflection`.
    I tried to fix it with the background-contrast guard and could not: measured,
    the deposit sits 195 V above its background in a footprint covering 0.6% of
    the crop. That is a LOCAL BRIGHT EXCESS, which is precisely the definition of
    a specular highlight. No spectral test can separate them.

    ⇒ the real discriminators are non-spectral and neither is built:
      * PERSISTENCE — a deposit stays on the module across the 80/80 overlap
        stack; a glint tracks the aircraft and will not repeat on that module.
        The frame-to-frame matching machinery already exists.
      * SPECULAR GEOMETRY — glint can only appear where the module normal
        bisects the sun and camera vectors.

    This test asserts today's TRUE behaviour so the limitation is visible and so
    the fix, when it lands, has something to flip.
    """
    t = np.full((256, 256), 45.0, dtype="float32")
    t[120:140, 120:140] = 55.0
    rgb = np.full((256, 256, 3), (55, 45, 40), dtype="uint8")
    rgb[120:140, 120:140] = 250

    assert is_specular_reflection(t, rgb, 55.0, fabricated=None) is True


def test_a_uniformly_bright_crop_is_NOT_glint():
    """Snow, a white TPO membrane, or a blown-out exposure. A specular highlight
    is a LOCAL excess over its own background — a crop that is bright everywhere
    has no highlight in it."""
    t = np.full((256, 256), 20.0, dtype="float32")
    rgb = np.full((256, 256, 3), 250, dtype="uint8")

    assert is_specular_reflection(t, rgb, 20.0, fabricated=None) is False


def test_a_glint_covering_the_whole_module_is_NOT_glint():
    """At ~3 cm GSD a specular lobe does not cover a 1.13 x 2.28 m module. If the
    footprint is most of the crop, the crop is bright — not reflecting."""
    t = np.full((256, 256), 60.0, dtype="float32")
    rgb = np.full((256, 256, 3), 255, dtype="uint8")

    assert is_specular_reflection(t, rgb, 60.0, fabricated=None) is False


def test_a_REAL_localised_glint_is_still_caught():
    """The control: the fix must not disable the gate it is repairing."""
    t = np.full((256, 256), 45.0, dtype="float32")
    t[120:140, 120:140] = 85.0                    # small, much hotter
    rgb = np.full((256, 256, 3), (55, 45, 40), dtype="uint8")
    rgb[120:140, 120:140] = 255                   # near-white exactly there

    assert is_specular_reflection(t, rgb, 85.0, fabricated=None) is True


def test_a_small_hot_spot_on_a_UNIFORMLY_BRIGHT_crop_is_not_glint():
    """🔴 Distinguishes the background-contrast guard from the footprint-fraction
    one. Here the footprint is TINY (0.6% of the crop, well inside the fraction
    limit) but the background is just as bright as the footprint — a white TPO
    membrane, snow, or a blown-out exposure with a warm spot on it.

    There is no local brightness EXCESS, so there is no highlight. Only the
    contrast guard can reject this; the fraction guard passes it.
    """
    t = np.full((256, 256), 20.0, dtype="float32")
    t[120:140, 120:140] = 30.0                    # small warm spot
    rgb = np.full((256, 256, 3), 250, dtype="uint8")   # bright EVERYWHERE

    foot_frac = (t >= 30.0 - 2.0).mean()
    assert foot_frac < 0.35, "fixture must sit inside the fraction limit"
    assert is_specular_reflection(t, rgb, 30.0, fabricated=None) is False
