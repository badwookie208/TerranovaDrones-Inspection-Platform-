"""4.5% of frames had no visible sibling, and nothing said so.

The M3T's two cameras do not fire together (~150 ms). When a pair's filename
stamps land either side of a clock tick the TIMESTAMP field differs while the
4-digit frame index still matches:

    DJI_20260811141936_0009_T.JPG
    DJI_20260811141935_0009_V.JPG    <- same index, one second earlier

`str.replace("_T.JPG", "_V.JPG")` then produces a path that does not exist.
Measured over 3,638 frames across three sorties: **165 (4.54%)**, every one with
exactly one index candidate, true deltas −1 s on 163 and +1 s on 2.

What that cost, per frame and silently: no RGB crop at all, so
`is_ground_crop` and `is_specular_reflection` both fail open, 13 of the artifact
rejector's 54 features go NaN, and the operator adjudicates with no colour pane.

⭐ The pairing is confirmed by a source the filenames cannot reach:
`capture_skew_from_xmp` on the fallback pairs reports dt_s 0.137 and 0.155 s,
indistinguishable from an exact-name control's 0.141 s.

⚠️ And the filename order is OPPOSITE to the exposure order — the visible file
is stamped a second EARLIER while its XMP `UTCAtExposure` is ~150 ms LATER. The
filename timestamp is therefore not a capture time and must never be used as
one.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from ml.inference.solar.thermal.crop_thumbnails import (
    _MAX_SIBLING_FILENAME_SKEW_S,
    _VISIBLE_INDEX_CACHE,
    resolve_visible_frame_path,
)


@pytest.fixture(autouse=True)
def _clear_cache():
    """The directory index is process-global; a leaked entry would make one
    test's tmp_path answer another's."""
    _VISIBLE_INDEX_CACHE.clear()
    yield
    _VISIBLE_INDEX_CACHE.clear()


def _write(folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / name
    p.write_bytes(b"x")
    return p


def _resolve(t: Path):
    return resolve_visible_frame_path({"raw_paths": [str(t)]})


# --------------------------------------------------------------------------
# the fix
# --------------------------------------------------------------------------

def test_a_pair_that_straddles_a_clock_SECOND_still_resolves(tmp_path):
    """🔴 THE 4.5%. The real shape, taken verbatim from block 087."""
    t = _write(tmp_path, "DJI_20260811141936_0009_T.JPG")
    v = _write(tmp_path, "DJI_20260811141935_0009_V.JPG")
    got = _resolve(t)
    assert got is not None, "the index fallback did not fire"
    assert got == (t, v)


def test_the_straddle_resolves_in_EITHER_direction(tmp_path):
    """163 of the 165 are −1 s and 2 are +1 s. A rail that only looked
    backwards would leave those two behind, and they would look exactly like
    the 'no sibling' case they came from."""
    t = _write(tmp_path, "DJI_20260811141936_0009_T.JPG")
    v = _write(tmp_path, "DJI_20260811141937_0009_V.JPG")
    assert _resolve(t) == (t, v)


def test_the_EXACT_name_is_still_preferred(tmp_path):
    """The fallback must not take over the 95% case. If both an exact match and
    an index match exist, the exact one wins — it is the pairing the camera
    itself asserted."""
    t = _write(tmp_path, "DJI_20260811141936_0009_T.JPG")
    exact = _write(tmp_path, "DJI_20260811141936_0009_V.JPG")
    _write(tmp_path, "DJI_20260811141935_0009_V.JPG")  # would also index-match
    assert _resolve(t)[1] == exact


# --------------------------------------------------------------------------
# the rails — a wrong pairing is worse than a missing one
# --------------------------------------------------------------------------

def test_an_AMBIGUOUS_index_is_REFUSED_not_tie_broken(tmp_path):
    """⛔ Two candidates ⇒ None, deliberately.

    A wrong pairing is strictly worse than a missing one: it produces a
    confidently incorrect RGB crop that both gates vote on and an operator
    adjudicates against, where a missing one merely fails open and is visible
    as an absence. Measured: 0 of 165 fallbacks were ambiguous and no sortie
    holds a duplicate `_V` index — so refusing costs nothing observed and
    guards a case that would be silent.
    """
    t = _write(tmp_path, "DJI_20260811141936_0009_T.JPG")
    _write(tmp_path, "DJI_20260811141935_0009_V.JPG")
    _write(tmp_path, "DJI_20260811141937_0009_V.JPG")
    assert _resolve(t) is None


def test_a_candidate_from_a_DIFFERENT_PASS_is_refused(tmp_path):
    """The rail that matters if indices ever repeat across sorties in one
    folder. A frame minutes away is a different patch of the array entirely —
    at 4.34 m/s, 60 s is ~260 m."""
    t = _write(tmp_path, "DJI_20260811141936_0009_T.JPG")
    _write(tmp_path, "DJI_20260811142036_0009_V.JPG")  # +60 s
    assert _resolve(t) is None


def test_the_rail_is_a_PLAUSIBILITY_bound_not_a_model_of_the_offset(tmp_path):
    """⚠️ 2 s is deliberately loose. The real separation is one clock tick,
    but the filename stamp is NOT the exposure time — the visible file is
    stamped a second EARLIER while its XMP says it was exposed ~150 ms LATER.
    Tightening this rail toward 150 ms would be a false precision built on a
    field that does not mean what it looks like.
    """
    assert _MAX_SIBLING_FILENAME_SKEW_S == 2
    t = _write(tmp_path, "DJI_20260811141936_0009_T.JPG")
    v = _write(tmp_path, "DJI_20260811141938_0009_V.JPG")  # exactly at the rail
    assert _resolve(t) == (t, v)


def test_a_MINUTE_rollover_is_one_second_not_forty_one(tmp_path):
    """🔑 A trap I fell into while measuring this: subtracting the raw
    `YYYYMMDDHHMMSS` integers makes 14:41:00 vs 14:40:59 read as **41**, and
    three frames looked like fabricated pairings that needed guarding against.
    They were ordinary one-second straddles. The comparison must be on parsed
    TIMES, not on the digits.
    """
    t = _write(tmp_path, "DJI_20260811144100_0158_T.JPG")
    v = _write(tmp_path, "DJI_20260811144059_0158_V.JPG")
    assert _resolve(t) == (t, v), "a minute rollover was read as a 41 s gap"


def test_a_non_DJI_filename_falls_through_rather_than_guessing(tmp_path):
    t = _write(tmp_path, "frame_T.JPG")
    _write(tmp_path, "DJI_20260811141935_0009_V.JPG")
    assert _resolve(t) is None


def test_no_sibling_at_all_is_still_None(tmp_path):
    """The control. Without it, a fallback that returned something for every
    input would pass every test above."""
    t = _write(tmp_path, "DJI_20260811141936_0009_T.JPG")
    assert _resolve(t) is None


def test_a_DELETED_file_in_a_cached_listing_is_not_returned(tmp_path):
    """⚠️ The directory index is cached per process. A stale entry must be
    able to cause a MISS — today's behaviour — and never a path that no longer
    exists, so every hit is re-checked with `is_file()`."""
    t = _write(tmp_path, "DJI_20260811141936_0009_T.JPG")
    v = _write(tmp_path, "DJI_20260811141935_0009_V.JPG")
    assert _resolve(t) == (t, v)          # populates the cache
    v.unlink()
    assert _resolve(t) is None


def test_an_UNREADABLE_directory_is_not_cached_as_empty(tmp_path):
    """🔴 The failure path must not produce the value that means 'fine'.

    If the card is pulled mid-run, an `OSError` while listing must not be
    stored as "this directory contains no visible frames" — the next call would
    read that empty map as a MEASURED absence and every subsequent frame would
    silently lose its RGB crop with no error anywhere.
    """
    import ml.inference.solar.thermal.crop_thumbnails as CT

    t = _write(tmp_path, "DJI_20260811141936_0009_T.JPG")
    _write(tmp_path, "DJI_20260811141935_0009_V.JPG")

    real = Path.iterdir

    def boom(self):
        raise OSError("the card was pulled")

    CT.Path.iterdir = boom
    try:
        assert _resolve(t) is None
    finally:
        CT.Path.iterdir = real
    assert str(tmp_path) not in _VISIBLE_INDEX_CACHE, "cached a failure as empty"
    assert _resolve(t) is not None, "the directory never recovered"


# --------------------------------------------------------------------------
# the duplication that caused the last bug
# --------------------------------------------------------------------------

def test_the_ARRAY_resolver_delegates_rather_than_repeating_the_surgery():
    """🔑 `resolve_visible_frame` and `resolve_visible_frame_path` resolved the
    sibling independently and drifted: the no-op-`replace` guard was earned in
    one and never back-ported to the other, so a `_T.jpg` path handed the
    THERMAL file to every RGB gate. Copying the guard across fixed that
    instance and left the shape intact — this fallback would have had to be
    written twice for the same reason. One implementation, pinned.
    """
    import inspect

    from ml.inference.solar.thermal.crop_thumbnails import resolve_visible_frame

    src = inspect.getsource(resolve_visible_frame)
    assert "resolve_visible_frame_path(extraction_provenance)" in src
    assert "_T.JPG" not in src, "the surgery is duplicated again"


def test_the_array_resolver_gets_the_straddling_sibling_too(tmp_path):
    """The behavioural half of the delegation: the fix must reach the function
    `detect` actually calls for the RGB crop, not only the path helper."""
    import cv2
    import numpy as np

    from ml.inference.solar.thermal.crop_thumbnails import resolve_visible_frame

    tmp_path.mkdir(parents=True, exist_ok=True)
    t = _write(tmp_path, "DJI_20260811141936_0009_T.JPG")
    cv2.imwrite(str(tmp_path / "DJI_20260811141935_0009_V.JPG"),
                np.full((8, 8, 3), 7, np.uint8))
    img = resolve_visible_frame({"raw_paths": [str(t)]})
    assert img is not None and img.shape == (8, 8, 3)


def test_a_stale_ABSENCE_is_re_listed_when_the_directory_CHANGES(tmp_path):
    """🔴 The dangerous direction, and the one `is_file()` cannot cover.

    `tnv.detect.run` is called IN-PROCESS by the operator app's worker, so the
    cache outlives a run. An operator who runs detect against a half-copied
    card, finishes the copy and re-runs without restarting the app would
    otherwise get the first run's "no sibling" answer for the entire second
    run — silently, for every frame. Keying on the directory's mtime makes the
    second listing happen.
    """
    t = _write(tmp_path, "DJI_20260811141936_0009_T.JPG")
    assert _resolve(t) is None          # caches the absence
    v = _write(tmp_path, "DJI_20260811141935_0009_V.JPG")
    assert _resolve(t) == (t, v), "the cached absence outlived the copy"


# --------------------------------------------------------------------------
# the rail on dt_s — the filename rails cannot reject a pairing that is wrong
# in EXPOSURE terms, and this is the quantity that can
# --------------------------------------------------------------------------

@pytest.mark.parametrize("dt", [-0.15, 0.0, -86400.0, 5.0])
def test_an_IMPLAUSIBLE_capture_dt_yields_no_correction(dt):
    """⛔ `abs()` was applied to the SPEED and never to dt.

    A negative dt does not shrink the correction — the direction logic assumes
    the visible fires after the thermal, so it points the vector BACKWARDS and
    doubles the offset it exists to remove. `capture_skew_offset_px`'s own
    docstring says "a sign error here doubles the offset instead of removing
    it" and nothing asserted the sign.

    -86400 is not hypothetical: `capture_skew_from_xmp._secs` parses
    seconds-within-day, so any pair straddling UTC midnight produces it.

    🔑 And it would not have failed loudly. The warp is BORDER_REPLICATE, so an
    absurd offset returns a crop that is 100% invented and uniform — and a
    uniform bright crop reads as a specular reflection.
    """
    from ml.inference.solar.thermal.crop_thumbnails import (
        thermal_visible_capture_skew_px,
    )
    assert thermal_visible_capture_skew_px(dt, 4.34, 0.0068) is None


def test_the_MEASURED_dt_still_produces_a_correction():
    """The control. A rail that refused everything would pass the test above
    and silently disable #812 entirely."""
    from ml.inference.solar.thermal.crop_thumbnails import (
        thermal_visible_capture_skew_px,
    )
    got = thermal_visible_capture_skew_px(0.1495, 4.34, 0.0068)
    assert got is not None and 90.0 < got < 100.0


# --------------------------------------------------------------------------
# where the frame-level counters live
# --------------------------------------------------------------------------

def test_the_frame_counters_are_sunk_ABOVE_the_no_crops_return():
    """🔴 PLACEMENT, not presence.

    Below `if not crops: return []` these could only count frames that produced
    modules — and the frames taking that branch are the bare-desert ones,
    roughly a third of this flight. Worse than a uniform undercount: the
    clock-second straddle is a timing artifact while bare-desert frames
    concentrate at row-end turns, so the populations correlate and the rate
    would not be comparable to the 4.54% measured over ALL frames.

    ⚠️ Asserted on source ORDER because exercising the real call needs a head,
    a segmenter and R-JPEG frames. A test that only checked the key was present
    would stay green with the block back below the return — which is precisely
    the bug.
    """
    src = Path("ml/inference/solar/thermal/detect.py").read_text(encoding="utf-8")
    sunk = src.index('("frames_examined", 1)')
    early_return = src.index("    if not crops:")
    assert sunk < early_return, (
        "the frame counters are below the no-crops return, so bare-desert "
        "frames cannot increment them")
    for key in ("frames_without_visible_sibling", "frames_with_unreadable_visible",
                "frames_visible_resolved_by_index", "frames_without_capture_skew"):
        assert '"%s"' % key in src


def test_no_sibling_and_UNREADABLE_sibling_are_counted_separately():
    """Two different failures. A missing sibling is a naming or copy problem; a
    sibling that exists and will not decode is a corrupt file on the card, and
    only one of those is fixed by re-copying."""
    src = Path("ml/inference/solar/thermal/detect.py").read_text(encoding="utf-8")
    assert '1 if _vpair is None else 0' in src
    assert '1 if (_vpair is not None and visible is None) else 0' in src
