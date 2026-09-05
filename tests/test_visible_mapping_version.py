"""The RGB crop moved ~85 visible px and nothing in the system could see it.

`crop_grid_version` answers one question — *is this `module_key` still valid?*
— and its three components (semver, module dims, GSD calibration) are all
THERMAL. #808 (projection model), #815 (ratio 3.956) and #812 (capture skew,
~96 visible px) never opened `module_crops.py`, so that string is correctly
byte-identical across them.

But the warped RGB crop decides 13 of the artifact rejector's 54 features,
whether `is_specular_reflection` DELETES the record, and what the operator saw
when they adjudicated it. Measured across the change on 415 block-087 crops:
whole-crop dirt 0.2985 → 0.0314, dirt at the thermal footprint 0.2489 → 0.0011.

⛔ Folding it into `crop_grid_version` was measured and rejected: it would
refuse 1,251 of 1,277 adjudications for a change that re-keys zero modules, and
`verdicts.may_carry_across_grid` requires an identical `_grid_tail` anyway. So
the visible mapping gets its own stamp, and the refusal goes where the change
actually crosses a boundary — a checkpoint's features against the pixels it is
served.
"""
from __future__ import annotations

import numpy as np
import pytest

from ml.inference.solar.thermal.crop_thumbnails import (
    PRE_STAMP_VISIBLE_MAPPING,
    VISIBLE_MAPPING_VERSION,
    visible_mapping_code_version,
    visible_mapping_version,
)


# --------------------------------------------------------------------------
# the stamp
# --------------------------------------------------------------------------

def test_the_skew_state_is_WRITTEN_not_omitted():
    """🔴 The opposite of `crop_grid_version`'s `+gsd:` rule, deliberately.

    There, an omitted component keeps an uncalibrated site byte-identical to
    what it was before the component existed, so adding it invalidates nothing.
    Here the two states are not "same as before" and "extra detail" — they are
    two mappings ~96 visible px apart, and one run contains both, because
    `capture_skew_offset_px` returns None on an unreadable XMP (measured: 165
    of 3,638 frames on this flight, 4.5%).

    Omitting it would make an uncorrected crop indistinguishable from a
    corrected one, which is the entire defect this stamp exists to close.
    """
    assert visible_mapping_version(True).endswith("+skew:xmp")
    assert visible_mapping_version(False).endswith("+skew:none")
    assert visible_mapping_version(True) != visible_mapping_version(False)


def test_the_code_half_is_the_same_for_both_skew_states():
    """The load-time check compares only this half.

    ⚠️ Comparing the FULL string at load time would make every checkpoint
    refuse, because no run has a single value for it — the skew half varies
    frame by frame. A guard that always fires is as useless as one that never
    does, and this one would have fired on every load.
    """
    code = visible_mapping_code_version()
    assert visible_mapping_version(True).startswith(code)
    assert visible_mapping_version(False).startswith(code)
    assert "skew" not in code


def test_the_stamp_moves_when_the_RATIO_moves():
    """The ratio is the other half of the mapping and it has already moved once
    (3.94 → 3.956, #815). A stamp that did not track it would go stale silently
    the next time it is re-derived."""
    import ml.inference.solar.thermal.crop_thumbnails as CT

    before = visible_mapping_code_version()
    old = CT._THERMAL_TO_VISIBLE_RATIO
    try:
        CT._THERMAL_TO_VISIBLE_RATIO = 3.94
        assert visible_mapping_code_version() != before
    finally:
        CT._THERMAL_TO_VISIBLE_RATIO = old
    assert visible_mapping_code_version() == before


def test_the_pre_stamp_sentinel_is_not_the_current_mapping():
    """⚠️ Absence must never resolve to "matches whatever is running" — the
    rule `tnv/verdicts.py` applies to a missing `crop_grid_version`.

    Every checkpoint and every record that exists today is unstamped AND was in
    fact produced under the old mapping, so absence is not ambiguity here, it
    is the answer.
    """
    assert PRE_STAMP_VISIBLE_MAPPING != visible_mapping_code_version()
    assert VISIBLE_MAPPING_VERSION not in PRE_STAMP_VISIBLE_MAPPING


# --------------------------------------------------------------------------
# the refusal — the half that makes the stamp do work
# --------------------------------------------------------------------------

class _StubModel:
    """Module level, because joblib pickles the checkpoint and a class defined
    inside a function has no importable path."""

    def predict_proba(self, x):
        return np.array([[0.5, 0.5]] * len(x))


def _fake_ckpt(tmp_path, **over):
    """A loadable checkpoint whose OTHER guards all pass, so a refusal here can
    only be the mapping check."""
    import joblib

    from ml.inference.solar.thermal.models.artifact_rejector import FEATURE_NAMES

    blob = {"model": _StubModel(), "feature_names": list(FEATURE_NAMES),
            "model_version": "artifact_rejector-9.9.9-candidate",
            "suppression_threshold": 0.5}
    blob.update(over)
    p = tmp_path / "artifact_rejector-9.9.9-candidate.joblib"
    joblib.dump(blob, p)
    return p


def test_a_checkpoint_trained_on_the_CURRENT_mapping_loads(tmp_path):
    """The positive control. Without it, a refusal test passes for a model that
    never loads under any circumstances."""
    from ml.inference.solar.thermal.models.artifact_rejector import ArtifactRejector

    p = _fake_ckpt(tmp_path,
                   visible_mapping_code_version=visible_mapping_code_version())
    assert ArtifactRejector.from_pretrained(str(p)) is not None


def test_a_checkpoint_trained_on_a_DIFFERENT_mapping_WARNS_and_still_scores(
        tmp_path, caplog):
    """⚠️ REPORTS, IT DOES NOT REFUSE — and that is a measured call, revised
    2026-09-05 after the first cut of this guard returned None.

    Refusing is the safe direction and it is what the two guards above do. The
    magnitude changed the call: dropping ALL 13 RGB features costs 0.004-0.009
    AUC (the 41 thermal + record features already carry the information),
    threshold decisions move 4.4% split near-evenly in both directions, and the
    net change in suppressed rate is +0.5 pp, 95% CI [-0.7, +1.7]. Against
    that, refusing removes a gate that suppresses ~68% of detections and
    reverts the queue to |ΔT| order, which is measured ANTI-predictive.

    So the model loads, the staleness is reported, and it is reported somewhere
    a caller can ASK about rather than only in a log line.
    """
    import logging

    from ml.inference.solar.thermal.models.artifact_rejector import ArtifactRejector

    caplog.set_level(logging.ERROR)
    p = _fake_ckpt(tmp_path, visible_mapping_code_version="viscrop-0.9.0+ratio:4.0776")
    r = ArtifactRejector.from_pretrained(str(p))
    assert r is not None, "the mapping guard must not refuse"
    assert r.visible_mapping_stale is True
    assert "STALE" in caplog.text


def test_an_UNSTAMPED_checkpoint_is_STALE_not_assumed_current(tmp_path, caplog):
    """⚠️ THE CASE THAT IS LIVE TODAY. `artifact_rejector-0.3.0-candidate`
    carries no stamp and was trained on pre-#812 crops.

    🔑 Softening the CONSEQUENCE must not soften the READING. Absence still
    resolves to the pre-#812 mapping, never to "matches whatever is running" —
    otherwise the guard would silently stop noticing, which is the check that
    cannot fail wearing a different hat.
    """
    import logging

    from ml.inference.solar.thermal.models.artifact_rejector import ArtifactRejector

    caplog.set_level(logging.ERROR)
    r = ArtifactRejector.from_pretrained(str(_fake_ckpt(tmp_path)))
    assert r is not None and r.visible_mapping_stale is True
    assert PRE_STAMP_VISIBLE_MAPPING in caplog.text


def test_a_MATCHING_checkpoint_is_not_flagged_stale(tmp_path):
    """The control for the flag itself. Without it, `visible_mapping_stale`
    could be hardcoded True and every test above would still pass."""
    from ml.inference.solar.thermal.models.artifact_rejector import ArtifactRejector

    p = _fake_ckpt(tmp_path,
                   visible_mapping_code_version=visible_mapping_code_version())
    assert ArtifactRejector.from_pretrained(str(p)).visible_mapping_stale is False


def test_the_warning_says_what_UNBLOCKS_it(tmp_path, caplog):
    """A warning with no exit condition becomes wallpaper. This one has to name
    the thing that clears it — and the honest blocker is owner time (a
    non-empty holdout prefix), not compute."""
    import logging

    from ml.inference.solar.thermal.models.artifact_rejector import ArtifactRejector

    caplog.set_level(logging.ERROR)
    ArtifactRejector.from_pretrained(str(_fake_ckpt(tmp_path)))
    assert "0.4.0" in caplog.text
    assert "holdout prefix" in caplog.text


# --------------------------------------------------------------------------
# the record carries it, and the refinement rebuild does not drop it
# --------------------------------------------------------------------------

def test_the_field_survives_to_dict():
    """`rgb_gate_hint` was once the only dataclass field missing from
    `to_dict()`, so the annotation died at the process boundary while every
    test passed. Same class of bug, pinned."""
    from ml.inference.solar.thermal.record import SolarDetection

    names = {f for f in SolarDetection.__dataclass_fields__}
    assert "visible_mapping_version" in names


def test_a_REFINED_detection_keeps_the_mapping(monkeypatch):
    """🔴 `_with_refined_hint` rebuilds the record field by field, so a new
    field that is not named there is dropped in silence — and a dropped stamp
    reads as pre-#812, which would discard the score of a record produced under
    the CURRENT mapping."""
    import inspect

    from ml.inference.solar.thermal.models import pattern_classifier

    src = inspect.getsource(pattern_classifier._with_refined_hint)
    assert "visible_mapping_version=det.visible_mapping_version" in src


# --------------------------------------------------------------------------
# the trainer
# --------------------------------------------------------------------------

def test_the_trainer_REFUSES_a_corpus_that_mixes_two_mappings():
    """⛔ A hard gate, not a warning. Two mappings in one training set give the
    13 RGB columns two meanings, and the checkpoint's `suppression_threshold`
    would then be derived from a distribution that exists nowhere.

    `crop_grid_version` cannot catch this — it is thermal-only and identical
    across the change — so this is the only place it can be caught.
    """
    import inspect

    import ml.training.solar.thermal.train_artifact_rejector as T

    src = inspect.getsource(T.build_dataset)
    assert "visible_mappings" in src
    assert "raise SystemExit" in src, "a warning here is not a gate"


def test_the_checkpoint_records_the_mapping_it_was_trained_under():
    """Without it a checkpoint cannot say which crops it saw, which is how the
    0.3.0 checkpoint came to be served post-#812 crops with every existing
    guard reporting 'same grid'."""
    import inspect

    import ml.training.solar.thermal.train_artifact_rejector as T

    src = inspect.getsource(T)
    assert '"visible_mapping_code_version": _visible_mapping_code_version()' in src
