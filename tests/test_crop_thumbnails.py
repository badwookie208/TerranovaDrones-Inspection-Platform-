from __future__ import annotations

"""Tests for per-detection crop thumbnails (review-queue adjudication images)."""

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

import ml.inference.solar.thermal.crop_thumbnails as ct
from ml.inference.solar.thermal.crop_thumbnails import (
    THUMBNAIL_SUBDIR,
    _GLINT_MAX_FOOTPRINT_FRAC_OF_CROP,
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


def test_a_hot_spot_on_a_BRIGHT_BUT_UNCLIPPED_crop_is_not_glint():
    """🔴 RE-SCOPED 2026-08-26. This test used to use a uniformly 250-value crop
    and justify it as "a white TPO membrane, snow, or a blown-out exposure".

    All three premises were wrong for this platform. There is no TPO and no snow
    on a Permian single-axis tracker array — and **the blown-out exposure IS the
    glint**: measured, a strong specular return saturates the whole RGB crop, so
    the very case the fixture called a false positive is the true positive. The
    test was pinning a falsehood, and the guard it pinned was suppressing 68 of
    86 real saturated glints.

    What the contrast guard should actually reject is a crop that is bright but
    NOT clipped — hazy glass, a washed exposure — where the footprint has no
    local excess AND is not at the sensor's white rail.
    """
    t = np.full((256, 256), 20.0, dtype="float32")
    t[120:140, 120:140] = 30.0                    # small warm spot
    # Bright everywhere, but well below the rail: V 235 with real saturation, so
    # `at_rail` is False and the contrast guard is the only thing that can act.
    rgb = np.full((256, 256, 3), 235, dtype="uint8")
    rgb[..., 0] = 200                             # give it colour: S ~ 38

    foot_frac = (t >= 30.0 - 2.0).mean()
    assert foot_frac < _GLINT_MAX_FOOTPRINT_FRAC_OF_CROP, (
        "fixture must sit inside the fraction limit or it proves nothing")
    assert is_specular_reflection(t, rgb, 30.0, fabricated=None) is False


# --------------------------------------------------------------------------- #
# 🔴 THE SENSOR'S WHITE RAIL BYPASSES THE LOCALITY GUARD — 2026-08-26
#
# The locality guard (`_GLINT_V_EXCESS_MIN`) was added in review to stop a
# uniformly bright crop reading as glint. Measured on 5,639 real module crops, it
# FIRES HARDEST ON THE STRONGEST GLINTS: a real specular return blows out the
# whole RGB crop, so `median(V_footprint) - median(V_background) ~ 0` and the
# guard vetoes. Of 86 unambiguous saturated specular artifacts it blocked 68 —
# and blocked zero for any other reason. Recall 79% -> 21%.
#
# The bypass: a footprint clipped at the sensor's white point IS a specular
# highlight whatever its background does.
# --------------------------------------------------------------------------- #

def _crop(bg, footprint, foot_frac):
    """`footprint` is a callable (k) -> (k,k,3) BGR, so a fixture can be
    non-uniform. That matters: my first attempt at the white-frame fixture used
    a UNIFORM patch, which gives spec_frac 1.0 where a real frame rail measures
    0.44 — and it made a correct gate look broken."""
    n = 256
    t = np.full((n, n), 50.0, dtype="float32")
    k = int(np.sqrt(foot_frac * n * n))
    t[10:10 + k, 10:10 + k] = 150.0
    rgb = np.full((n, n, 3), bg, dtype="uint8")
    rgb[10:10 + k, 10:10 + k] = footprint(k)
    return t, rgb


def _rail(k):
    """A real glint: clipped at the sensor's white point, no tail. Measured
    V_med 255 / S_med 0-1."""
    return np.full((k, k, 3), 255, dtype="uint8")


def test_a_SATURATED_glint_is_caught_even_when_its_background_is_blown_out_too():
    """🔴 THE CASE THE GUARD WAS BLINDING. This is what the module docstring
    calls the definition of glint — "a clean glint saturates" — and before the
    rail bypass the gate returned False on it."""
    t, rgb = _crop(bg=250, footprint=_rail, foot_frac=0.05)

    assert is_specular_reflection(t, rgb, float(t.max()), fabricated=None) is True


def test_a_saturated_glint_on_a_DARK_module_is_still_caught():
    """The case the guard did handle. Both must pass, or the fix has traded one
    blindness for another."""
    t, rgb = _crop(bg=40, footprint=_rail, foot_frac=0.05)

    assert is_specular_reflection(t, rgb, float(t.max()), fabricated=None) is True


def test_a_WHOLE_MODULE_wash_is_glint():
    """🔴 "A specular lobe does not cover a whole module" is false at this site:
    41% of the 156 operator-labelled reflections exceed a 0.35 footprint
    fraction, p90 = 0.99. The old 0.35 cap discarded 64 of 156 for free."""
    t, rgb = _crop(bg=250, footprint=_rail, foot_frac=0.60)

    assert 0.60 > 0.35, "fixture must exceed the OLD cap or it proves nothing"
    assert is_specular_reflection(t, rgb, float(t.max()), fabricated=None) is True


def test_the_white_ALUMINIUM_FRAME_is_not_glint():
    """🔴 Removing the 75 °C floor exposed the gate to the 70% of detections it
    never used to see, and the brightest thing down there is the white aluminium
    module frame and mounting rail — not glint.

    Measured: frame rails read V_med ~229 / S_med ~20 with spec_frac ~0.44, real
    glint reads 255 / 0-1 at spec_frac 1.00. The fixture models that mixture
    rather than a uniform patch, because a uniform one does not occur."""
    rng = np.random.default_rng(0)

    def frame(k):
        # Both MEASURED properties at once: V_med ~229 AND spec_frac ~0.44. An
        # earlier fixture matched only spec_frac and left V_med at 55, so it
        # never reached the rail threshold and could not pin it — four mutants
        # walked through it.
        a = np.zeros((k, k, 3), dtype="uint8")
        spec = rng.random((k, k)) < 0.44
        a[spec] = np.array([222, 229, 232], dtype="uint8")    # V 232, S ~11
        a[~spec] = np.array([150, 210, 229], dtype="uint8")   # V 229, S ~88
        return a

    t, rgb = _crop(bg=40, footprint=frame, foot_frac=0.05)

    import cv2
    hsv = cv2.cvtColor(rgb, cv2.COLOR_BGR2HSV)
    k = int(np.sqrt(0.05 * 256 * 256))
    fv = hsv[10:10 + k, 10:10 + k, 2]
    fs = hsv[10:10 + k, 10:10 + k, 1]
    assert 220 <= float(np.median(fv)) <= 235, (
        f"fixture must reproduce the MEASURED frame V_med ~229, got "
        f"{float(np.median(fv)):.0f} — otherwise it never reaches the rail "
        f"threshold and cannot pin it")
    assert float(np.median(fs)) > 10.0, "measured frame S_med ~20, not at the rail"

    assert is_specular_reflection(t, rgb, float(t.max()), fabricated=None) is False


def test_a_bright_but_SATURATED_object_is_not_glint():
    """🔴 Pins the rail's SATURATION half. A specular highlight is white because
    the reflection is the sun's own spectrum — saturation collapses. A bright
    ORANGE object (hot dirt, a vehicle roof) can hit V 255 and is not glint.

    Without this the S threshold could be loosened to 45 and nothing would fail.
    """
    t, rgb = _crop(bg=40,
                   footprint=lambda k: np.full((k, k, 3), (0, 140, 255), "uint8"),
                   foot_frac=0.05)

    import cv2
    hsv = cv2.cvtColor(rgb, cv2.COLOR_BGR2HSV)
    k = int(np.sqrt(0.05 * 256 * 256))
    assert float(np.median(hsv[10:10 + k, 10:10 + k, 2])) >= 250, "must be at V rail"
    assert float(np.median(hsv[10:10 + k, 10:10 + k, 1])) > 45, "but strongly coloured"

    assert is_specular_reflection(t, rgb, float(t.max()), fabricated=None) is False


def test_a_real_defect_on_dark_glass_is_never_glint():
    """The one that must never move. Measured: 470 operator-confirmed defects
    read V_med p50 76 / S_med p50 50 — nowhere near the rail."""
    t, rgb = _crop(bg=40, footprint=lambda k: np.full((k, k, 3), 70, "uint8"),
                   foot_frac=0.02)

    assert is_specular_reflection(t, rgb, float(t.max()), fabricated=None) is False


# --------------------------------------------------------------------------- #
# where the rail thresholds actually BITE
#
# 🔑 `at_rail` only changes an outcome when it BYPASSES the excess guard — and
# the excess guard only acts when the background is bright. On a dark module the
# excess is large either way, so a loosened rail changes nothing and a fixture
# built there cannot pin the threshold. Both of these put the footprint on a
# WASHED-OUT crop, which is the only place the number is load-bearing.
# --------------------------------------------------------------------------- #

def test_the_white_frame_on_a_WASHED_OUT_crop_is_still_not_glint():
    """Pins `_GLINT_RAIL_V_MIN`. The frame reads V_med ~229; the rail is 250. If
    the rail were loosened to 225 the frame would clear it, bypass the excess
    guard, and be suppressed as glint on every hazy frame."""
    rng = np.random.default_rng(1)

    def frame(k):
        a = np.zeros((k, k, 3), dtype="uint8")
        spec = rng.random((k, k)) < 0.44
        a[spec] = np.array([222, 229, 232], dtype="uint8")
        a[~spec] = np.array([150, 210, 229], dtype="uint8")
        return a

    t, rgb = _crop(bg=245, footprint=frame, foot_frac=0.05)   # washed background

    import cv2
    hsv = cv2.cvtColor(rgb, cv2.COLOR_BGR2HSV)
    k = int(np.sqrt(0.05 * 256 * 256))
    v_med = float(np.median(hsv[10:10 + k, 10:10 + k, 2]))
    assert 225 <= v_med < 250, (
        f"fixture must sit BETWEEN a loosened rail (225) and the real one (250), "
        f"got {v_med:.0f} — otherwise it cannot pin the threshold")

    assert is_specular_reflection(t, rgb, float(t.max()), fabricated=None) is False


def test_a_bright_SLIGHTLY_COLOURED_footprint_on_a_washed_crop_is_not_glint():
    """Pins `_GLINT_RAIL_S_MAX`. Measured: real glint collapses to S 0-1; the
    module frame sits near S 20. At V 255 with S ~20 this is not a specular
    return, and loosening the rail's saturation to 45 would call it one."""
    t, rgb = _crop(bg=245,
                   footprint=lambda k: np.full((k, k, 3), (235, 250, 255), "uint8"),
                   foot_frac=0.05)

    import cv2
    hsv = cv2.cvtColor(rgb, cv2.COLOR_BGR2HSV)
    k = int(np.sqrt(0.05 * 256 * 256))
    v_med = float(np.median(hsv[10:10 + k, 10:10 + k, 2]))
    s_med = float(np.median(hsv[10:10 + k, 10:10 + k, 1]))
    assert v_med >= 250, f"must be at the V rail, got {v_med:.0f}"
    assert 10 < s_med <= 45, (
        f"fixture must sit BETWEEN the real S rail (10) and a loosened one (45), "
        f"got {s_med:.0f}")

    assert is_specular_reflection(t, rgb, float(t.max()), fabricated=None) is False


def test_a_DESATURATED_but_UNCLIPPED_footprint_is_not_glint():
    """Pins `_GLINT_RAIL_V_MIN` from below — the frame fixture above cannot,
    because its saturation blocks the rail first whatever V is set to.

    Near-white but not clipped, with no local excess: hazy glass, a frame rail in
    shade. Measured, real glint clips at V_med 255 with no tail; loosening the
    rail to 225 would sweep this whole population in.

    ⚠️ The margin between 250 and 255 is a JUDGEMENT, not a measurement — the
    data show glint at 255 and the module frame at 229, and nothing distinguishes
    250 from 255. Tightening it to 255 is not pinned, deliberately, because
    inventing a test for a boundary nobody measured would pin a guess.
    """
    t, rgb = _crop(bg=245,
                   footprint=lambda k: np.full((k, k, 3), 238, "uint8"),
                   foot_frac=0.05)

    import cv2
    hsv = cv2.cvtColor(rgb, cv2.COLOR_BGR2HSV)
    k = int(np.sqrt(0.05 * 256 * 256))
    v_med = float(np.median(hsv[10:10 + k, 10:10 + k, 2]))
    s_med = float(np.median(hsv[10:10 + k, 10:10 + k, 1]))
    assert 225 <= v_med < 250, (
        f"must sit between a loosened rail (225) and the real one (250), got {v_med:.0f}")
    assert s_med <= 10, (
        f"and must CLEAR the saturation test, or S blocks the rail before V does "
        f"and the fixture pins nothing — got S {s_med:.0f}")

    assert is_specular_reflection(t, rgb, float(t.max()), fabricated=None) is False



# ---------------------------------------------------------------------------
# The EXTENT veto: a glint's bright patch is BIG; a false fire's is small.
# ---------------------------------------------------------------------------
# ⛔ These replace six tests written against a SHAPE story ("a lobe is an AREA, a
# frame is a LINE") that the field data refuted — 1/elongation is 0.695 on glint
# against 0.710 on ground, i.e. INVERTED, and 82% of real firings had the bright
# component's long side clamped at the crop edge, making "thickness" area/256.
# Those tests passed because their synthetic rails and discs were built to match
# the story rather than the field. A fixture drawn from the hypothesis cannot
# test the hypothesis.
#
# Every fixture below asserts the crop DOES fire with the veto disabled before
# asserting what the veto does to it.


def _fires_without_veto(t, rgb, peak, monkeypatch):
    monkeypatch.setattr(ct, "_GLINT_MIN_LOBE_THICKNESS_FRAC", 0.0)
    fired = is_specular_reflection(t, rgb, peak, fabricated=None)
    monkeypatch.undo()
    return fired


def _patch_crop(covered_frac, peak=70.0, base=45.0):
    """A bright, clipped, near-white SOLID patch covering ``covered_frac``."""
    side = int(round((covered_frac * 256 * 256) ** 0.5))
    t = np.full((256, 256), base, dtype="float32")
    t[20:20 + side, 20:20 + side] = peak
    rgb = np.full((256, 256, 3), (55, 45, 40), dtype="uint8")
    rgb[20:20 + side, 20:20 + side] = 255
    return t, rgb, peak


def test_TWO_CROSSING_BRIGHT_MEMBERS_are_not_glint(monkeypatch):
    """The false-fire shape, taken from the field rather than from a story.

    The ground false fires are not solid patches and not single rails: they are
    thin bright members CROSSING the crop, and their statistics are reproduced by
    two 9 px members to three significant figures — simulated thickness 17.68 /
    fill 0.069 against a measured worst case of 17.77 / 0.069. That is also why
    20 px is not "several times a frame member": it is 2.2 of them, and a crop
    holding three would score 26.4 and sail through. Since #728 moved the crop
    inset 0.12 -> 0.06, members-per-crop went UP.

    Measured on the production path over 1,275 adjudications, this population
    held ALL 16 ground false fires and 8 of the 10 human-confirmed real defects
    the gate was deleting as glint.
    """
    t = np.full((256, 256), 45.0, dtype="float32")
    rgb = np.full((256, 256, 3), (55, 45, 40), dtype="uint8")
    for sl in (np.s_[120:129, :], np.s_[:, 60:69]):
        t[sl] = 70.0
        rgb[sl] = 255

    import cv2
    hsv = cv2.cvtColor(rgb, cv2.COLOR_BGR2HSV)
    foot = t >= 68.0
    measured = ct._bright_lobe_thickness_frac(
        hsv[..., 2].astype("float32"), hsv[..., 1].astype("float32"), foot)
    assert measured * 256 == pytest.approx(17.7, abs=0.5), (
        "the fixture must reproduce the measured worst-case false fire, or it is "
        "testing a shape the field does not contain; got %.1f px" % (measured * 256))

    assert _fires_without_veto(t, rgb, 70.0, monkeypatch) is True, (
        "fixture must reach the veto, or this test pins nothing")
    assert is_specular_reflection(t, rgb, 70.0, fabricated=None) is False


def test_a_LARGE_bright_patch_survives_the_veto(monkeypatch):
    """The other side. Reflection catches measured 86/146 -> 84/146: not zero
    cost, but the broad lobes must never be what is lost.
    """
    t, rgb, peak = _patch_crop(0.20)
    assert _fires_without_veto(t, rgb, peak, monkeypatch) is True
    assert is_specular_reflection(t, rgb, peak, fabricated=None) is True


def test_the_extent_statistic_does_not_move_with_crop_RESOLUTION():
    """A raw-pixel threshold silently mis-scales: measured, the same scene at
    128 px destroyed real glints and at 512 px reverted to pre-veto behaviour,
    with nothing tying the constant to the 256 px ``out_hw`` default. A fraction
    cannot drift that way, and this asserts it rather than trusting it.
    """
    import cv2

    def extent_at(size):
        side = int(round((0.10 * size * size) ** 0.5))
        rgb = np.full((size, size, 3), (55, 45, 40), dtype="uint8")
        rgb[5:5 + side, 5:5 + side] = 255
        foot = np.zeros((size, size), dtype=bool)
        foot[5:5 + side, 5:5 + side] = True
        hsv = cv2.cvtColor(rgb, cv2.COLOR_BGR2HSV)
        return ct._bright_lobe_thickness_frac(
            hsv[..., 2].astype("float32"), hsv[..., 1].astype("float32"), foot)

    assert extent_at(128) == pytest.approx(extent_at(256), abs=0.005)
    assert extent_at(512) == pytest.approx(extent_at(256), abs=0.005)


def test_extent_scores_the_LARGEST_touched_blob_not_an_arbitrary_one():
    """A footprint straddling a frame rail AND the lobe beside it touches both.
    Scoring the smaller one would let a real glint be vetoed by a rail it merely
    overlaps.
    """
    import cv2

    rgb = np.full((256, 256, 3), (55, 45, 40), dtype="uint8")
    rgb[10:19, :] = 255                                            # a thin rail
    yy, xx = np.mgrid[0:256, 0:256]
    rgb[((yy - 150) ** 2 + (xx - 128) ** 2) <= 45 ** 2] = 255      # a broad lobe

    foot = np.zeros((256, 256), dtype=bool)
    foot[10:19, 100:140] = True
    foot[140:160, 118:138] = True
    hsv = cv2.cvtColor(rgb, cv2.COLOR_BGR2HSV)
    extent = ct._bright_lobe_thickness_frac(
        hsv[..., 2].astype("float32"), hsv[..., 1].astype("float32"), foot)

    assert extent > ct._GLINT_MIN_LOBE_THICKNESS_FRAC, (
        "must score the LOBE, not the rail; got %.3f" % extent)


def test_the_veto_ABSTAINS_when_the_bands_are_DECOUPLED(monkeypatch):
    """The abstention is unreachable ONLY because the lobe mask and the
    ``spec_frac`` band are the same two constants, so a firing guarantees
    something to measure. That coupling is incidental, not designed.

    ⚠️ This is the only thing standing between the code and a live defect: with
    the suite as it was, mutating the guard from ``is not None and`` to
    ``is None or`` — suppress whenever the extent cannot be measured — passed all
    57 tests.
    """
    t = np.full((256, 256), 45.0, dtype="float32")
    t[110:150, 110:150] = 70.0
    rgb = np.full((256, 256, 3), (55, 45, 40), dtype="uint8")
    rgb[110:150, 110:150] = (250, 250, 250)

    monkeypatch.setattr(ct, "_GLINT_LOBE_V_MIN", 254)

    import cv2
    hsv = cv2.cvtColor(rgb, cv2.COLOR_BGR2HSV)
    foot = t >= (70.0 - 2.0)
    assert ct._bright_lobe_thickness_frac(
        hsv[..., 2].astype("float32"), hsv[..., 1].astype("float32"), foot) is None, (
        "fixture must actually reach the abstention, or this pins nothing")

    assert is_specular_reflection(t, rgb, 70.0, fabricated=None) is True, (
        "an unmeasurable extent must leave the verdict ALONE, not suppress it")


def test_the_veto_can_only_turn_a_firing_OFF_never_ON(monkeypatch):
    """The safety property that makes a one-flight-tuned constant shippable: the
    veto is applied AFTER the verdict and only ever subtracts, whatever its value.
    """
    t = np.full((256, 256), 45.0, dtype="float32")
    t[120:140, 120:140] = 70.0
    dark = np.full((256, 256, 3), 40, dtype="uint8")

    for threshold in (0.0, 0.08, 1.0):
        monkeypatch.setattr(ct, "_GLINT_MIN_LOBE_THICKNESS_FRAC", threshold)
        assert is_specular_reflection(t, dark, 70.0, fabricated=None) is False
        monkeypatch.undo()


def test_the_extent_veto_does_not_measure_INVENTED_pixels():
    """``is_specular_reflection`` promises invented pixels are excluded from EVERY
    statistic, and this one was breaking that promise: ``foot`` was
    fabricated-excluded but the bright COMPONENT was measured over the whole crop.
    ``BORDER_REPLICATE`` inflates it in the direction that makes the veto NOT
    fire, so the gate silently reverts to pre-veto behaviour — the failure path
    producing the value that means "fine". 9 of 116 real firings carry fabricated
    pixels, one at 49% of the crop.
    """
    V = np.full((256, 256), 60.0, dtype="float32")
    S = np.full((256, 256), 120.0, dtype="float32")
    foot = np.zeros((256, 256), dtype=bool)

    V[120:128, 20:80] = 255.0
    S[120:128, 20:80] = 2.0                                 # small, real
    foot[120:128, 20:80] = True

    fabricated = np.zeros((256, 256), dtype=bool)
    fabricated[100:200, 80:240] = True                      # large, invented
    V[100:200, 80:240] = 255.0
    S[100:200, 80:240] = 2.0

    inflated = ct._bright_lobe_thickness_frac(V, S, foot, None)
    honest = ct._bright_lobe_thickness_frac(V, S, foot, fabricated)

    assert inflated > ct._GLINT_MIN_LOBE_THICKNESS_FRAC, (
        "fixture must inflate past the floor, or it pins nothing (%.3f)" % inflated)
    assert honest < ct._GLINT_MIN_LOBE_THICKNESS_FRAC, (
        "the real, sensor-seen blob is small; got %.3f" % honest)
