"""Sub-string (bypass-diode) candidate geometry.

Synthetic modules, because the point of these tests is that the RULE behaves as
described — real crops would test the site as much as the code.

🔑 **A band is a set of COLUMNS, spanning the module's full length.** Three
bypass diodes divide a module across its width, and `module_crops_from_mask`
sets the crop's width to the module pitch with no inset, so a fraction measured
on the column axis is a true fraction of the module. Every fixture here is built
that way; a fixture built on ROWS would be testing a fault that does not exist.
"""
from __future__ import annotations

import numpy as np
import pytest

from ml.inference.solar.thermal.submodule import (
    HALF_LENGTH_FILL_BAND,
    MIN_LENGTH_FILL,
    ONE_THIRD_BAND,
    TWO_THIRDS_BAND,
    SubmoduleGeometry,
    hot_geometry,
)

COOL = 40.0
HOT = 50.0          # +10 K, comfortably over the +3 K threshold
SIZE = 60           # 60x60 "module"


def _module(hot_cols: "slice | None" = None, *, cool: float = COOL) -> np.ndarray:
    """A module with a full-length hot band over ``hot_cols``."""
    t = np.full((SIZE, SIZE), cool, dtype=np.float64)
    if hot_cols is not None:
        t[:, hot_cols] = HOT
    return t


# --------------------------------------------------------------------------- #
# the bands
# --------------------------------------------------------------------------- #

def test_a_contiguous_third_is_a_one_third_candidate():
    """One dead cell string out of three."""
    g = hot_geometry(_module(slice(0, 20)), baseline_c=COOL)

    assert g is not None
    assert g.band == "one_third"
    assert g.is_candidate is True
    assert ONE_THIRD_BAND[0] <= g.band_width_frac < ONE_THIRD_BAND[1]
    assert g.length_fill == pytest.approx(1.0)


def test_a_contiguous_two_thirds_is_a_two_thirds_candidate():
    """🔴 PR-1 found 115 modules at ~1/3 and ZERO at ~2/3, and could not say
    whether 2/3 faults are rare at that site or whether the heuristic drops
    them. Measured 2026-08-20: NEITHER — its crop-median baseline made the band
    unreachable. This pins that the band is REACHABLE with a frame-wide
    baseline, so a future zero is a fact about the site."""
    g = hot_geometry(_module(slice(0, 40)), baseline_c=COOL)

    assert g is not None
    assert g.band == "two_thirds"
    assert TWO_THIRDS_BAND[0] <= g.band_width_frac < TWO_THIRDS_BAND[1]


def test_a_half_length_band_is_a_half_cut_candidate():
    """A half-cut module wires two strings in parallel halves, so one half of
    one string can fault alone: the RIGHT width, about HALF the length.

    🔴 Kept as its own outcome rather than folded into `one_third`. The 2/3 band
    read as absent for months because a real variant had no way to be reported;
    a half-cut fault classified as a full-length one would repeat that shape in
    the opposite direction — present in the output, wrong about what it is."""
    t = _module()
    t[0:30, 0:20] = HOT                     # a third of the width, half the length

    g = hot_geometry(t, baseline_c=COOL)

    assert g is not None
    assert g.band == "half_cut"
    assert ONE_THIRD_BAND[0] <= g.band_width_frac < ONE_THIRD_BAND[1]
    assert HALF_LENGTH_FILL_BAND[0] <= g.length_fill < HALF_LENGTH_FILL_BAND[1]


def test_a_single_cell_hotspot_is_not_a_candidate():
    """~1/60 of a module. This is the class the rule must NOT fire on."""
    t = _module()
    t[10:18, 10:18] = HOT       # 64 of 3600 px ~ 1.8%

    # Nothing survives the column projection at all: eight hot rows lift those
    # columns' means by 1.3 K, under the 3 K threshold.
    assert hot_geometry(t, baseline_c=COOL) is None


def test_a_whole_hot_module_is_not_a_candidate():
    """Above both bands — a uniformly warm module is the uniform_anomaly
    detector's business, not this rule's."""
    g = hot_geometry(_module(slice(0, SIZE)), baseline_c=COOL)

    assert g is not None
    assert g.band_width_frac == pytest.approx(1.0)
    assert g.band is None


def test_half_a_module_falls_between_the_bands():
    """The WIDTH bands are deliberately not contiguous — 1/2 is neither 1/3 nor
    2/3, and a fault that splits a module down the middle is not something three
    bypass diodes can produce."""
    g = hot_geometry(_module(slice(0, 30)), baseline_c=COOL)

    assert g is not None
    assert g.band_width_frac == pytest.approx(0.5)
    assert g.band is None


# --------------------------------------------------------------------------- #
# length fill — the property that DEFINES the class
#
# 🔴 This replaced a 2-D connected-components estimator, measured 2026-08-25.
# A sub-string fault is CONSTANT down the module, so it survives projection
# intact, while a hotspot's halo does not. Against 42 operator-labelled diode
# faults and 118 rejected adjudications from the same site, the 2-D version
# fired on 2/42; this one fires on 22/42 at 2/118 on the controls — 30.9x
# enrichment. (Recall against LABELS, not ground truth.)
# --------------------------------------------------------------------------- #

def _striped(cols: slice, hot_rows: int, block: int = 4) -> np.ndarray:
    """A band over ``cols`` broken into horizontal stripes ``block`` rows thick,
    hot on about ``hot_rows`` of the module's 60. Stripes are kept >= 3 rows so
    they survive the 3x3 opening — a fixture whose stripes were erased by the
    opening would be testing the kernel, not the fill rule."""
    t = _module()
    placed, r = 0, 0
    while placed < hot_rows and r < SIZE:
        n = min(block, hot_rows - placed, SIZE - r)
        t[r:r + n, cols] = HOT
        placed += n
        r += n + 2
    return t


def test_a_ragged_band_is_not_a_candidate():
    """🔴 The guard that matters, and the one the mutant hunts.

    Right width, hot over two thirds of the length — a module speckled down one
    third of its width, not a dead string. `MIN_LENGTH_FILL` is the only thing
    rejecting it: the width check alone accepts it, and lowering the constant to
    0.60 turns this into a false positive."""
    t = _striped(slice(0, 20), hot_rows=40)

    g = hot_geometry(t, baseline_c=COOL)

    assert g is not None
    assert ONE_THIRD_BAND[0] <= g.band_width_frac < ONE_THIRD_BAND[1], (
        f"setup must put the run IN the width band, got {g.band_width_frac:.3f}")
    assert HALF_LENGTH_FILL_BAND[1] <= g.length_fill < MIN_LENGTH_FILL, (
        "setup must land the fill between the half-cut band and the full-length "
        f"floor, got {g.length_fill:.3f}")
    assert g.band is None


def test_a_band_broken_ACROSS_its_length_is_still_one_band():
    """🔴 Why the 2-D estimator was replaced rather than retuned.

    The same dead string, with a cool gap partway down it — two separate blobs
    to connected components, whose largest is 0.16 of the module and misses the
    0.25 floor. Projected along the module it is one run at a third of the
    width, which is what it physically is. This is the geometry behind the
    2/42 -> 22/42 difference on the labelled faults."""
    t = _module(slice(0, 20))
    t[28:32, 0:20] = COOL              # a gap, splitting it into two blobs

    g = hot_geometry(t, baseline_c=COOL)

    assert g is not None
    assert g.band == "one_third"
    assert g.length_fill >= MIN_LENGTH_FILL


def test_the_band_is_found_at_the_MEASURED_delta_not_a_comfortable_one():
    """🔴 The constant, at the size it actually occurs.

    Every other fixture here uses +10 K, which any plausible threshold catches —
    so all of them pass with `_HOT_DELTA_K` back at its old 5.0 and prove
    nothing about it. A bypassed sub-string stops converting, and the ~16% of
    absorbed flux that used to leave as electricity becomes heat over the same
    area: 0.16 x 982 / (20-30) = 5.2-7.9 K, with measured band bulk dT of 5.5 K.
    A 5.0 K threshold cuts through the middle of that distribution and
    fragments the band; this fixture sits at +4 K, inside it."""
    t = _module()
    t[:, 0:20] = COOL + 4.0

    g = hot_geometry(t, baseline_c=COOL)

    assert g is not None, "a +4 K band is inside the measured distribution"
    assert g.band == "one_third"


def test_the_WIDEST_run_wins_not_the_last_one():
    """A module can be hot in more than one place. The band is the widest
    contiguous run, and scanning left to right without keeping the maximum
    silently reports whichever run happens to sit furthest right."""
    t = _module(slice(0, 20))          # the real band
    t[:, 50:55] = HOT                  # a narrow strip further right

    g = hot_geometry(t, baseline_c=COOL)

    assert g is not None
    assert g.band_width_frac == pytest.approx(20 / 60, abs=0.01)
    assert g.band == "one_third"


def test_a_narrow_full_length_strip_is_not_a_third():
    """🔴 The width FLOOR, which nothing else here exercises.

    A hot strip running the module's whole length but only a sixth of its width
    — an array edge, a rail, a mounting shadow — has perfect length fill and is
    not a cell string. Only `ONE_THIRD_BAND[0]` rejects it."""
    g = hot_geometry(_module(slice(0, 9)), baseline_c=COOL)

    assert g is not None
    assert g.length_fill == pytest.approx(1.0)
    assert g.band_width_frac == pytest.approx(0.15, abs=0.01)
    assert g.band is None


def test_length_fill_reports_how_far_down_the_module_the_band_runs():
    t = _module()
    t[0:45, 0:20] = HOT

    g = hot_geometry(t, baseline_c=COOL)

    assert g is not None
    assert g.length_fill == pytest.approx(0.75, abs=0.02)


# --------------------------------------------------------------------------- #
# never raises
# --------------------------------------------------------------------------- #

def test_a_uniform_module_has_no_hot_region():
    assert hot_geometry(_module()) is None


@pytest.mark.parametrize(
    "bad",
    [
        np.zeros((0, 0)),
        np.zeros(10),                       # 1-D
        np.zeros((4, 4, 3)),                # 3-D
        np.full((10, 10), np.nan),
        "not an array",
        None,
    ],
)
def test_malformed_input_yields_none_rather_than_raising(bad):
    """One bad crop must not take down a frame of 58 modules."""
    assert hot_geometry(bad) is None


def test_geometry_is_frozen():
    """The record travels into detection records; it must not be mutated
    downstream."""
    g = SubmoduleGeometry(0.33, 0.9, 0.33, "one_third")
    with pytest.raises(Exception):
        g.band_width_frac = 0.5  # type: ignore[misc]


# --------------------------------------------------------------------------- #
# the baseline collapse — why baseline_c exists
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("hot_cols", [35, 40, 45])
def test_the_crop_median_fallback_cannot_see_a_fault_over_half_the_module(hot_cols):
    """🔴 The measurement that explains PR-1's zero.

    With the baseline taken from the crop itself, a region covering more than
    half the module moves the median INTO the hot area, so `>= median + delta`
    matches nothing. The fault does not score low — it disappears entirely.

    This is pinned rather than fixed-and-forgotten because the fallback still
    exists for single-crop analysis, and anyone using it needs to know its
    ceiling is 50% of a module."""
    assert hot_geometry(_module(slice(0, hot_cols))) is None


@pytest.mark.parametrize("hot_cols", [35, 40])
def test_a_frame_wide_baseline_sees_exactly_those_faults(hot_cols):
    """The same crops, with a baseline that does not come from inside them."""
    g = hot_geometry(_module(slice(0, hot_cols)), baseline_c=COOL)

    assert g is not None
    assert g.band == "two_thirds"


def test_an_injected_baseline_is_preferred_over_the_crop_median():
    """Not merely a fallback — when both are available the injected one wins,
    which is what makes the 2/3 band reachable at all."""
    t = _module(slice(0, 40))          # 67% hot, crop median is HOT

    assert hot_geometry(t) is None                       # crop median: blind
    assert hot_geometry(t, baseline_c=COOL) is not None  # frame median: sees it


# --------------------------------------------------------------------------- #
# emission is OFF — turned on 2026-08-25 (#722), turned back off (#723)
#
# ⚠️ The rate that was recorded as the reason to keep it off was wrong ("~2,048
# detections, ~100 per frame"); measured, the emitter produces 0.55/frame. That
# refutation was correct and it was NOT a reason to turn emission on, because it
# addressed the volume and not the validity.
#
# 🔴 What the candidates are, measured over 1,973 real modules: three diodes
# divide a module in thirds, so a real population must pile band widths at 0.333
# and 0.667. Measured width sd is 0.056 (one_third) and 0.081 (two_thirds)
# against 0.058 / 0.072 expected if width were UNIFORM across the acceptance
# window — indistinguishable from noise, and two_thirds is ANTI-clustered at
# 0.667. Cause: the crop grid is not registered to the module grid, so a crop is
# typically a blend of two adjacent modules.
#
# 🔑 The cost is POISONED LABELS, not false positives. See the guard comment in
# detect.py and docs/scoping/submodule-emitter-dead-path-2026-08-25.md.
# --------------------------------------------------------------------------- #

def test_emission_is_OFF():
    import importlib

    detect = importlib.import_module("ml.inference.solar.thermal.detect")
    assert detect.SUBMODULE_EMISSION_ENABLED is False


def test_the_band_helper_refuses_while_emission_is_off():
    """🔴 THE GATE ITSELF, not the flag's value.

    A crop that unambiguously IS a one-third candidate still yields None,
    because the helper checks the flag before measuring. Asserting only that
    the flag reads False passes just as happily when the call site ignores it —
    that mutant survived on 2026-08-20 until this test existed."""
    import importlib

    detect = importlib.import_module("ml.inference.solar.thermal.detect")
    definitely_a_candidate = _module(slice(0, 20))

    # The pure rule sees it...
    assert hot_geometry(definitely_a_candidate, baseline_c=COOL).band == "one_third"
    # ...and the gated helper refuses anyway.
    assert detect._submodule_band(definitely_a_candidate, COOL) is None


def test_the_gate_STILL_WORKS_when_switched_on(monkeypatch):
    """The other direction. A gate that cannot be opened is not a gate, and the
    rule has to stay usable as the measurement instrument — every number in the
    guard comment was produced by calling `hot_geometry` directly."""
    import importlib

    detect = importlib.import_module("ml.inference.solar.thermal.detect")
    monkeypatch.setattr(detect, "SUBMODULE_EMISSION_ENABLED", True)

    assert detect._submodule_band(_module(slice(0, 20)), COOL) == "one_third"


def test_no_frame_baseline_still_refuses_regardless_of_the_flag(monkeypatch):
    """The other gate, and it is not the feature flag. Without a frame-wide
    baseline the only reference is the crop itself, whose ceiling is 50% of a
    module — emitting on it would reintroduce the blindness this class exists
    to fix. Checked with the flag ON so the feature flag cannot mask it."""
    import importlib

    detect = importlib.import_module("ml.inference.solar.thermal.detect")
    monkeypatch.setattr(detect, "SUBMODULE_EMISSION_ENABLED", True)

    assert detect._submodule_band(_module(slice(0, 20)), None) is None


# --------------------------------------------------------------------------- #
# the emitted hint must route to bypass_diode
#
# `record._translate_pattern_hint` already carries `sub_string -> substring`,
# and `PATTERN_TO_CLASS` routes `substring -> bypass_diode` (dT 15-30, High).
# That whole path was wired long ago and never had a producer. Emitting the BAND
# NAME instead translates to None, so the finding arrives hint-less and falls
# through to the dT fallback - where bypass_diode happens to sit first at 15-30,
# classifying correctly BY ACCIDENT inside that band and arbitrarily outside it.
# --------------------------------------------------------------------------- #

def test_the_emitted_hint_routes_to_bypass_diode():
    """End to end through the SHIPPED translation and mapping, not a copy."""
    import importlib

    record = importlib.import_module("ml.inference.solar.thermal.record")
    from tnv.classify import PATTERN_TO_CLASS

    translated = record._translate_pattern_hint("sub_string", "submodule")
    assert translated == "substring"
    assert PATTERN_TO_CLASS[translated] == "bypass_diode"


def test_a_band_name_would_NOT_route_anywhere():
    """🔴 The bug this replaced. Pinned so nobody 'simplifies' the hint back to
    the band name — it fails silently, by arriving hint-less rather than by
    erroring."""
    import importlib

    record = importlib.import_module("ml.inference.solar.thermal.record")

    for band in ("one_third", "two_thirds", "half_cut"):
        assert record._translate_pattern_hint(band, "submodule") is None


def test_the_emitter_sends_that_exact_hint():
    """Reads the source rather than the constant, because the value is written
    inline at the construction site."""
    import inspect, importlib

    detect = importlib.import_module("ml.inference.solar.thermal.detect")
    src = inspect.getsource(detect._emit_submodule_candidate)

    assert 'pattern_hint="sub_string"' in src
    assert "pattern_hint=band" not in src


# --------------------------------------------------------------------------- #
# the band itself must SURVIVE to the record
#
# 🔴 It did not. `_emit_submodule_candidate` took `band`, and the comment beside
# the hint said "the band itself is not lost: it rides on `submodule_band`" —
# but no such field existed and the argument was dropped on the floor. The three
# bands were indistinguishable in every artefact downstream, and the comment
# asserting otherwise is what made it invisible.
# --------------------------------------------------------------------------- #

def test_the_record_carries_the_specific_band():
    import inspect, importlib

    detect = importlib.import_module("ml.inference.solar.thermal.detect")
    src = inspect.getsource(detect._emit_submodule_candidate)

    assert "submodule_band=band" in src, (
        "the emitter accepts `band` and must store it; dropping it silently is "
        "the bug this test exists for")


def test_the_band_reaches_the_serialised_form():
    """to_dict enumerates fields by hand, so a new field is dropped from every
    artefact on disk unless it is added there too."""
    from shapely.geometry import Point

    from ml.inference.solar.thermal.record import SolarDetection

    det = SolarDetection(
        tenant_id="t", mission_id="m", site_id="s", source_type="rjpeg",
        geometry=Point(-102.0, 31.9), delta_t_c=6.0, confidence=0.5,
        pattern_hint="sub_string", model_version="submodule-0.1.0-scaffold",
        head_key="hotspot", extraction_provenance={},
        submodule_band="half_cut",
    )

    assert det.to_dict()["submodule_band"] == "half_cut"


def test_the_band_defaults_to_None_on_every_other_head():
    """A `hotspot` record has no band, and must say so rather than inheriting
    one."""
    from shapely.geometry import Point

    from ml.inference.solar.thermal.record import SolarDetection

    det = SolarDetection(
        tenant_id="t", mission_id="m", site_id="s", source_type="rjpeg",
        geometry=Point(-102.0, 31.9), delta_t_c=12.0, confidence=0.8,
        pattern_hint="single_cell", model_version="hotspot_unet-0.4.0-prod",
        head_key="hotspot", extraction_provenance={},
    )

    assert det.submodule_band is None
    assert det.to_dict()["submodule_band"] is None


# --------------------------------------------------------------------------- #
# ✅ THE EMITTER CAN NOW CONSTRUCT A RECORD — repaired 2026-08-25 (D-SM1)
#
# It could not, from the day it landed (#687) until this fix. Four independent
# fatals, each firing on the FIRST candidate, and none reached by any test
# because every test stopped at `_submodule_band` — the helper that decides
# WHETHER to emit:
#
#   1. `pixel_polygon_to_wgs84` imported inside `predict()`   -> NameError
#   2. `save_thermal_crop` / `save_bgr_crop`, same            -> NameError
#   3. `confidence=None` against a required float             -> ValueError
#   4. `head_key="submodule"` outside the closed set          -> ValueError
#
# 🔑 The lesson these tests encode: a flag that makes a feature safe also hides
# whether the thing behind it works. Gated code needs a test that calls it with
# the gate BYPASSED. See docs/scoping/submodule-emitter-dead-path-2026-08-25.md.
# --------------------------------------------------------------------------- #

_GEOTRANSFORM = (-102.0, 1e-6, 0.0, 31.9, 0.0, -1e-6)
_SEGMENTER_MV = "module_segmenter-0.2.0-prod"
_GRID_V = "cropgrid-1.0.0+dims:1.130x2.280"


#: What `predict()` measures once per frame and hands to the emitter.
_VIS_MAP = "viscrop-1.0.0+ratio:3.9560+skew:xmp"


def _emit(thumbnail_dir=None, band="one_third"):
    import importlib

    detect = importlib.import_module("ml.inference.solar.thermal.detect")
    return detect._emit_submodule_candidate(
        _module(slice(0, 20)), np.zeros((SIZE, SIZE, 3), np.uint8),
        [(0, 0), (60, 0), (60, 60), (0, 60)], band,
        geotransform=_GEOTRANSFORM, crs="EPSG:4326", gsd=0.01,
        capture_pose=None, image_hw=(512, 640), extraction_provenance={},
        tenant_id="t", mission_id="m", site_id="s", source_type="rjpeg",
        frame_key="f1", crop=type("C", (), {"module_key": "k"})(),
        frame_panel_median_c=COOL, capture_timestamp_utc=None,
        thumbnail_dir=thumbnail_dir, segmenting=_SEGMENTER_MV,
        # Keyword-only with no default, for the same reason `segmenting` is: the
        # emitted `module_id` is an INDEX INTO A GRID and is meaningless without
        # the grid that produced it.
        grid_version=_GRID_V,
        # Keyword-only with no default, like `grid_version` and
        # `segmenting` above and for the same stated reason.
        visible_mapping=_VIS_MAP,
    )


def test_the_CROP_GRID_is_stamped_on_the_candidate():
    """Same reasoning as the segmenter stamp above, for a different consumer.
    `module_id` is an index into a grid; without the grid identity a verdict
    recorded against a re-keyed grid joins onto different glass silently."""
    assert _emit().crop_grid_version == _GRID_V


def test_the_emitter_constructs_a_record():
    """Fatals 1, 3 and 4 at once — this call is what never ran."""
    det = _emit()

    assert det is not None
    assert det.head_key == "submodule"
    assert det.submodule_band == "one_third"
    assert det.pattern_hint == "sub_string"
    assert det.delta_t_c == pytest.approx(10.0)


def test_the_emitter_writes_its_thumbnails():
    """🔴 Fatal 2 SEPARATELY, because it only fires when `thumbnail_dir` is set.

    A test that always passed None would leave `save_thermal_crop` /
    `save_bgr_crop` exactly as unresolvable as they were — the branch that
    references them would never execute. That is the same gap that hid all four
    fatals in the first place."""
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        det = _emit(thumbnail_dir=Path(tmp))

        assert det.thermal_thumbnail is not None, "the thermal crop was not saved"
        written = list(Path(tmp).iterdir())
        assert written, f"nothing was written to {tmp}"


def test_a_RULE_reports_no_confidence_rather_than_a_number():
    """🔴 D-SM1, decided 2026-08-25. A rule has no posterior, and a fabricated
    1.0 would be indistinguishable at every surface from a model that was
    certain. `None` is the statement; the field is nullable, not defaulted."""
    det = _emit()

    assert det.confidence is None
    assert det.to_dict()["confidence"] is None


def test_the_candidate_can_never_reach_a_customer():
    """🔴 The safety that makes all of the above acceptable. The rule is staged
    `-scaffold`, and the publishability gate requires EVERY `+`-joined component
    to end `-prod`. If this ever passes, a candidate no human has confirmed is
    one publishable run away from a deliverable."""
    from tnv.detect import _is_publishable_model_version

    det = _emit()

    # ⚠️ NOT `endswith("-scaffold")` — the version is COMPOSED, so the string
    # ends with the segmenter's `-prod`. Every `+`-joined component is checked
    # independently, and it is the ORIGINATING component that carries the rule's
    # stage. A test that checked only the tail would read this record as
    # production-staged.
    assert det.model_version.split("+")[0].endswith("-scaffold")
    assert _is_publishable_model_version(det.model_version) is False


def test_the_SEGMENTER_is_stamped_on_the_candidate():
    """🔴 `_combine_model_versions` is the publishability gate's only sense
    organ: a model whose version does not reach it is NOT GATED AT ALL. The
    candidate exists because a segmenter cut this crop out of the frame, and the
    emitter used to stamp the bare rule version.

    Inert today — `-scaffold` fails the gate on its own — but it ARMS on
    promotion: `submodule_geometry-1.0.0-prod` would pass while a `-candidate`
    segmenter decided which pixels the rule ever saw."""
    from tnv.detect import _is_publishable_model_version

    det = _emit()

    assert det.model_version == f"submodule_geometry-0.1.0-scaffold+segment:{_SEGMENTER_MV}"
    # And the composed string is what the gate reads, component by component.
    promoted = det.model_version.replace("0.1.0-scaffold", "1.0.0-prod")
    assert _is_publishable_model_version(promoted) is True
    assert _is_publishable_model_version(
        promoted.replace("-prod+segment", "-prod+segment").replace(
            f"segment:{_SEGMENTER_MV}", "segment:module_segmenter-0.3.0-candidate")
    ) is False, "a non-prod segmenter must sink the record it shaped"


def test_the_segmenter_stamp_is_MANDATORY_not_defaulted():
    """Keyword-only with no default, for the reason `_combine_model_versions`
    gives: a convention you must remember is a convention that gets forgotten."""
    import importlib, inspect

    detect = importlib.import_module("ml.inference.solar.thermal.detect")
    sig = inspect.signature(detect._emit_submodule_candidate)
    param = sig.parameters["segmenting"]

    assert param.kind is inspect.Parameter.KEYWORD_ONLY
    assert param.default is inspect.Parameter.empty


def test_the_CALL_SITE_passes_the_real_segmenter_version():
    """🔴 The carry, not the classification — the mutant that survived.

    Every other stamp test calls the emitter directly with a version string of
    the test's own choosing, so all of them pass while `_detect_per_module`
    hands it a literal `None`. The parameter being mandatory only forces the
    caller to say SOMETHING; it cannot force the caller to say the truth."""
    import importlib, inspect

    detect = importlib.import_module("ml.inference.solar.thermal.detect")
    src = inspect.getsource(detect._detect_per_module)
    call = src[src.index("_emit_submodule_candidate("):]
    call = call[:call.index("if cand is not None")]

    assert 'MODEL_VERSION_REGISTRY["segment"]' in call, (
        "the emit call site is not passing the segmenter's real version")
    assert "segmenter is not None" in call, (
        "the stamp must be conditional on a segmenter having actually run — "
        "claiming one when none ran is the same lie in the other direction")


def test_the_rejector_does_NOT_score_it():
    """Out of distribution: the rejector is trained only on hotspot-head
    detections at one site. `None` reads as KEEP in `tnv.suppression`, which is
    correct — an unscored finding must never read as 'certainly an artifact'."""
    det = _emit()

    assert det.artifact_score is None
    assert det.artifact_rejector_version is None
