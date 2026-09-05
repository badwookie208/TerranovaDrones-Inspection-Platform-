from __future__ import annotations

"""Tests for the artifact rejector and the queue ordering it drives.

Most of these pin what must happen when the model is ABSENT or WRONG, because
that is where a scoring model does damage quietly: a missing checkpoint that
silently scores 0.0 would mark every detection "certainly real", and a column
mismatch would feed every tree the wrong feature and still return a confident
number.
"""

import numpy as np
import pytest

from ml.inference.solar.thermal.models.artifact_rejector import (
    FEATURE_NAMES,
    ArtifactRejector,
    extract_features,
)


def _crop(base=55.0, hot=None, size=64):
    t = np.full((size, size), base, dtype=np.float32)
    if hot:
        y0, y1, x0, x1, dk = hot
        t[y0:y1, x0:x1] = base + dk
    return t


# --------------------------------------------------------------------------
# Feature extraction
# --------------------------------------------------------------------------

def test_the_feature_row_matches_the_declared_names():
    f = extract_features(_crop(hot=(20, 30, 20, 30, 12.0)), None)
    assert f.shape == (len(FEATURE_NAMES),)


def test_features_are_invariant_to_a_constant_temperature_OFFSET():
    """🔑 Everything except `t_base` is expressed in kelvin ABOVE the crop's own
    median, so a warmer day must not move them. Without this the model would key
    on absolute site temperature and fail at the next site."""
    hot = (20, 30, 20, 30, 12.0)
    a = extract_features(_crop(50.0, hot), None)
    b = extract_features(_crop(65.0, hot), None)
    i = FEATURE_NAMES.index("t_base")
    assert a[i] == pytest.approx(50.0, abs=0.01)
    assert b[i] == pytest.approx(65.0, abs=0.01)
    rest = [j for j in range(len(FEATURE_NAMES)) if j != i]
    np.testing.assert_allclose(a[rest], b[rest], rtol=1e-5, atol=1e-5)


def test_features_are_NOT_invariant_to_a_temperature_SCALE():
    """The complement of the test above, and the reason the input contract says
    real °C: a crop whose contrast is stretched is a DIFFERENT observation, and
    the model must be able to tell. If this ever passes, the features have gone
    back to being per-crop normalised and the p2-p98 PNG bug is back."""
    a = extract_features(_crop(55.0, (20, 30, 20, 30, 6.0)), None)
    b = extract_features(_crop(55.0, (20, 30, 20, 30, 18.0)), None)
    assert not np.allclose(a, b, rtol=1e-3, atol=1e-3)


def test_a_hot_BAND_and_a_hot_BLOB_of_equal_area_differ():
    """The distinction the RGB dirt test could not make: an inter-row ground
    strip runs across the crop, a cell hotspot does not."""
    band = extract_features(_crop(55.0, (28, 36, 0, 64, 12.0)), None)
    blob = extract_features(_crop(55.0, (20, 36, 20, 36, 12.0)), None)
    i = FEATURE_NAMES.index("t_band")
    assert band[i] > blob[i]


def test_a_missing_visible_crop_yields_NaN_not_zero():
    """0.0 dirt is a real reading — a clean module. Absent must be distinguishable
    from clean, or the model learns 'no RGB' means 'no dirt'."""
    f = extract_features(_crop(hot=(20, 30, 20, 30, 12.0)), None)
    for name in ("r_dirt_all", "r_dirt_centre", "r_V_med"):
        assert np.isnan(f[FEATURE_NAMES.index(name)])


def test_absent_record_fields_are_NaN_not_zero():
    """`rec_base_rel = 0.0` means 'exactly at the frame median', a real and
    common value. Absent must not masquerade as it."""
    f = extract_features(_crop(hot=(20, 30, 20, 30, 12.0)), None)
    for name in ("rec_base_rel", "rec_delta_t", "rec_conf"):
        assert np.isnan(f[FEATURE_NAMES.index(name)])
    g = extract_features(_crop(hot=(20, 30, 20, 30, 12.0)), None,
                         baseline_minus_frame_median_c=0.0, delta_t_c=0.0, confidence=0.0)
    for name in ("rec_base_rel", "rec_delta_t", "rec_conf"):
        assert g[FEATURE_NAMES.index(name)] == 0.0


# --------------------------------------------------------------------------
# Loading: absence and mismatch must not produce confident numbers
# --------------------------------------------------------------------------

def test_a_missing_checkpoint_returns_None_rather_than_raising(tmp_path):
    """🔴 Unlike ModuleSegmenter, absence here is NOT fatal — this only orders a
    queue. But it must be None, never a model that scores 0.0."""
    assert ArtifactRejector.from_pretrained(str(tmp_path / "nope.joblib")) is None


def test_a_checkpoint_whose_features_disagree_is_REFUSED(tmp_path):
    """🔴 A silent column mismatch feeds every tree the wrong feature and still
    returns a confident score. Refuse instead."""
    joblib = pytest.importorskip("joblib")
    p = tmp_path / "bad.joblib"
    joblib.dump({"model": object(), "feature_names": list(FEATURE_NAMES[:-3])}, p)
    assert ArtifactRejector.from_pretrained(str(p)) is None


def test_a_corrupt_checkpoint_returns_None(tmp_path):
    p = tmp_path / "corrupt.joblib"
    p.write_bytes(b"not a joblib file")
    assert ArtifactRejector.from_pretrained(str(p)) is None


class _FixedScore:
    """Module level so joblib can pickle it — a locally-defined class cannot be."""

    def predict_proba(self, x):
        return np.array([[0.4, 0.6]])


class _Boom:
    def predict_proba(self, x):
        raise RuntimeError("inference exploded")


def test_a_scoring_failure_returns_None_not_a_default():
    r = ArtifactRejector(_Boom(), FEATURE_NAMES)
    assert r.score(np.zeros(len(FEATURE_NAMES))) is None


def test_a_wrong_width_row_is_refused():
    class _Any:
        def predict_proba(self, x):
            return np.array([[0.5, 0.5]])
    r = ArtifactRejector(_Any(), FEATURE_NAMES)
    assert r.score(np.zeros(3)) is None
    assert r.score(np.zeros(len(FEATURE_NAMES))) == pytest.approx(0.5)


# --------------------------------------------------------------------------
# The queue ordering, which is the only consumer
# --------------------------------------------------------------------------

def _item(did, dt, score):
    from tnv.review_queue import ReviewItem
    return ReviewItem(detection_id=did, delta_t_c=dt, artifact_score=score,
                      class_slug="single_cell_hotspot")


def _sorted(items):
    """Uses the SHIPPED sort key, not a copy — a re-implementation here would
    keep passing after the production ordering changed."""
    from tnv.review_queue import queue_sort_key
    return sorted(items, key=queue_sort_key)


def test_the_queue_puts_most_likely_REAL_first_not_hottest_first():
    """🔴 The whole point. |ΔT| is ANTI-predictive (AUC 0.337 over 500 labels),
    so hottest-first puts the worst candidates at the top."""
    hot_artifact = _item("hot_artifact", 30.0, 0.95)
    cool_real = _item("cool_real", 17.0, 0.02)
    order = [it.detection_id for it in _sorted([hot_artifact, cool_real])]
    assert order == ["cool_real", "hot_artifact"]


def test_unscored_items_sort_after_scored_ones():
    """A partly-ordered queue is harder to reason about than a segmented one."""
    order = [it.detection_id for it in _sorted(
        [_item("unscored", 30.0, None), _item("scored_artifact", 18.0, 0.9)])]
    assert order == ["scored_artifact", "unscored"]


def test_unscored_items_keep_the_delta_t_order_among_themselves():
    order = [it.detection_id for it in _sorted(
        [_item("cooler", 18.0, None), _item("hotter", 25.0, None)])]
    assert order == ["hotter", "cooler"]


def test_an_unscored_item_is_not_treated_as_score_zero():
    """🔴 None must not coerce to 0.0 — that would rank an unscored detection as
    'certainly a real defect' and put it above everything."""
    order = [it.detection_id for it in _sorted(
        [_item("unscored", 18.0, None), _item("very_likely_real", 18.0, 0.001)])]
    assert order[0] == "very_likely_real"


def test_the_MONITOR_tier_is_deprioritized_below_reportable_defects():
    """🔴 Sub-threshold warm cells are not IEC-reportable — the same population
    split `count_stability.reportable_anomalies` makes on the owner's D-CS2
    decision. Adjudicating them cannot produce a finding.

    This filter's ABSENCE was invisible while the queue was |ΔT|-ordered, because
    monitor detections are sub-floor by definition and never reached the top-N.
    Ranking by artifact score exposed it: re-selecting over all 5,837 block-087
    detections put 359 monitor items into 500 slots, 75% of the queue below the
    IEC 10 K floor. An ordering can hide a missing population filter for as long
    as the two happen to correlate.
    """
    from tnv.classify import MONITOR_CLASS_SLUG
    from tnv.review_queue import ReviewItem, queue_sort_key

    monitor = ReviewItem(detection_id="monitor", delta_t_c=8.0,
                         artifact_score=0.0001, class_slug=MONITOR_CLASS_SLUG)
    reportable = ReviewItem(detection_id="reportable", delta_t_c=12.0,
                            artifact_score=0.48, class_slug="single_cell_hotspot")
    order = [it.detection_id for it in sorted([monitor, reportable], key=queue_sort_key)]
    assert order == ["reportable", "monitor"], (
        "a monitor item must sort below a reportable one even when the model is "
        "far more confident the monitor item is real"
    )


def test_soiling_is_still_deprioritized():
    """The pre-existing member of the same set — adding the monitor class must
    not have replaced it."""
    from tnv.review_queue import DEPRIORITIZED_CLASSES
    assert "soiling" in DEPRIORITIZED_CLASSES


def test_a_checkpoint_stamped_with_a_DIFFERENT_version_is_refused(tmp_path):
    """🔴 Caught for real on 2026-08-17: the filename and the `_version.py`
    registry both said 0.2.0 while the blob inside said 0.1.0, because the
    training script wrote it before the version bump. Every detection would then
    carry a model_version that never produced it, and nothing would say so.
    """
    joblib = pytest.importorskip("joblib")
    p = tmp_path / "artifact_rejector-0.2.0-candidate.joblib"
    joblib.dump({"model": object(), "feature_names": list(FEATURE_NAMES),
                 "model_version": "artifact_rejector-0.1.0-candidate"}, p)
    assert ArtifactRejector.from_pretrained(str(p)) is None


def test_a_checkpoint_stamped_with_the_MATCHING_version_loads(tmp_path):
    """The complement — the guard must refuse DRIFT, not refuse everything.

    ⚠️ 2026-09-05: this fixture now has to stamp the VISIBLE MAPPING too.
    `from_pretrained` gained a third refusal (ADR-0034) and an unstamped
    checkpoint resolves to the pre-#812 mapping by design, so without this the
    test would fail for a reason that has nothing to do with what it asserts —
    and a positive control that fails for the wrong reason is worse than none.
    """
    from ml.inference.solar.thermal.crop_thumbnails import (
        visible_mapping_code_version,
    )

    joblib = pytest.importorskip("joblib")
    p = tmp_path / "artifact_rejector-0.2.0-candidate.joblib"
    joblib.dump({"model": _FixedScore(), "feature_names": list(FEATURE_NAMES),
                 "model_version": "artifact_rejector-0.2.0-candidate",
                 "visible_mapping_code_version": visible_mapping_code_version()}, p)
    r = ArtifactRejector.from_pretrained(str(p))
    assert r is not None
    assert r.score(np.zeros(len(FEATURE_NAMES))) == pytest.approx(0.6)
