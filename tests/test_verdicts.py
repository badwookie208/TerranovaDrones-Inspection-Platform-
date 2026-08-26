"""Operator verdicts reaching the deliverable — D-BD3.

The thing under test is a mapping from three verdict values onto what a customer
report says and what it charges for. Most of these pin a DECISION, not an
implementation: each one is a choice about what a human's judgement is allowed to
do to a number.
"""
from __future__ import annotations

import logging

import pytest

from tnv.classify import _load_thresholds, classify
from tnv.verdicts import (
    RECLASSIFYING_VERDICTS,
    WITHHOLDING_VERDICTS,
    apply_verdicts,
)

THRESHOLDS = _load_thresholds()


def _anoms(*specs):
    """Classified anomalies built through the SHIPPED classifier.

    Not hand-constructed: the overlay overwrites fields the classifier sets, so a
    fixture that set them itself could agree with the overlay while both
    disagreed with production.
    """
    from tnv.classify import RawAnomaly

    raws = [
        RawAnomaly(id=i, lat=31.9, lon=-102.1, delta_t_c=dt, pattern_hints=list(h))
        for i, dt, h in specs
    ]
    return classify(raws)


def _monitor_finding():
    """A real bypass-diode fault as the pipeline sees it today: the head calls it
    a sub-floor single cell, so it lands in the monitor tier at ZERO derate."""
    (a,) = _anoms(("d1", 7.1, ["sub_threshold_warm_cell"]))
    assert a.class_slug == "warm_cell_monitor"
    assert a.production_derate == 0.0
    return a


# --------------------------------------------------------------------------- #
# the money case
# --------------------------------------------------------------------------- #

def test_a_confirmed_diode_fault_stops_being_priced_at_zero():
    """🔴 THE CASE THIS EXISTS FOR. 42 of these on block 087: an operator
    confirmed `bypass_diode`, and the deliverable went on saying
    `warm_cell_monitor` / Low / derate 0.0 / "not a work order"."""
    a = _monitor_finding()

    ov = apply_verdicts([a], {"d1": {"verdict": "confirmed",
                                     "verdict_class": "bypass_diode"}}, THRESHOLDS)

    assert a.class_slug == "bypass_diode"
    assert a.production_derate == pytest.approx(0.333)
    assert a.severity == "High"
    assert "Monitor" not in a.recommended_action
    assert a.priority != "P3"
    assert ov.reclassified == 1


def test_the_MODEL_S_answer_is_preserved_not_overwritten():
    """An audit has to be able to ask what the detector said before a human
    touched it. `class_slug` moves; `model_class_slug` remembers."""
    a = _monitor_finding()

    apply_verdicts([a], {"d1": {"verdict": "confirmed",
                                "verdict_class": "bypass_diode"}}, THRESHOLDS)

    assert a.model_class_slug == "warm_cell_monitor"
    assert a.class_slug == "bypass_diode"
    assert a.verdict == "confirmed"
    assert a.verdict_class == "bypass_diode"


def test_EVERY_derived_field_moves_together():
    """🔴 A half-applied override is worse than none: a finding carrying the new
    class with the old derate is priced wrong AND reads as authoritative."""
    a = _monitor_finding()
    before = (a.class_name, a.severity, a.recommended_action,
              a.production_derate, a.priority)

    apply_verdicts([a], {"d1": {"verdict": "confirmed",
                                "verdict_class": "bypass_diode"}}, THRESHOLDS)

    after = (a.class_name, a.severity, a.recommended_action,
             a.production_derate, a.priority)
    for i, (b, c) in enumerate(zip(before, after)):
        assert b != c, f"field {i} did not move with the class"
    cfg = THRESHOLDS["anomaly_classes"]["bypass_diode"]
    assert a.class_name == cfg["label"]
    assert a.severity == cfg["severity"]
    assert a.recommended_action == cfg["default_action"]
    assert a.production_derate == pytest.approx(cfg["production_derate"])


# --------------------------------------------------------------------------- #
# what each verdict is allowed to do
# --------------------------------------------------------------------------- #

def test_a_rejection_withholds_but_does_not_delete():
    """Same posture as artifact suppression. A gate nobody can see is a gate
    nobody can check, so the finding stays in `analysis/` and in the coverage
    statement — it is only kept out of the deliverable."""
    a = _monitor_finding()

    ov = apply_verdicts([a], {"d1": {"verdict": "rejected",
                                     "rejection_reason": "ground"}}, THRESHOLDS)

    assert a.withheld_from_deliverable is True
    assert ov.rejected == 1


def test_a_rejection_does_NOT_reclassify_even_with_a_class():
    """🔴 A rejection says what a thing is NOT. Letting it set the class would
    let "that's ground" install a defect class on the record it just denied."""
    a = _monitor_finding()

    apply_verdicts([a], {"d1": {"verdict": "rejected",
                                "verdict_class": "bypass_diode"}}, THRESHOLDS)

    assert a.class_slug == "warm_cell_monitor"
    assert a.model_class_slug is None
    assert a.withheld_from_deliverable is True
    # 🔑 And pin the CONSTANT, not only the outcome. Today the withholding
    # branch returns before the reclassifying one, so putting "rejected" into
    # RECLASSIFYING_VERDICTS changes no behaviour and no behavioural test can
    # see it — an equivalent mutant that stops being equivalent the moment
    # someone reorders the two branches.
    assert "rejected" not in RECLASSIFYING_VERDICTS


def test_UNSURE_does_not_withhold():
    """🔑 Pins a decision, not an implementation. An inspector who could not tell
    has NOT said the finding is unreal; treating hesitation as rejection would
    quietly shrink the deliverable every time the imagery was hard to read."""
    a = _monitor_finding()

    apply_verdicts([a], {"d1": {"verdict": "unsure"}}, THRESHOLDS)

    assert a.withheld_from_deliverable is False
    assert a.verdict == "unsure"
    assert a.class_slug == "warm_cell_monitor"
    assert "unsure" not in WITHHOLDING_VERDICTS
    assert "unsure" not in RECLASSIFYING_VERDICTS


def test_a_confirmation_that_AGREES_changes_nothing():
    """The inspector confirmed it is real; they did not reclassify it."""
    a = _monitor_finding()

    ov = apply_verdicts([a], {"d1": {"verdict": "confirmed",
                                     "verdict_class": "warm_cell_monitor"}},
                        THRESHOLDS)

    assert a.class_slug == "warm_cell_monitor"
    assert a.model_class_slug is None
    assert a.verdict == "confirmed"
    assert ov.confirmed == 1 and ov.reclassified == 0


def test_a_confirmation_with_NO_class_changes_nothing():
    a = _monitor_finding()

    apply_verdicts([a], {"d1": {"verdict": "confirmed", "verdict_class": None}},
                   THRESHOLDS)

    assert a.class_slug == "warm_cell_monitor"
    assert a.model_class_slug is None
    assert a.verdict == "confirmed"


def test_an_UNADJUDICATED_finding_is_untouched():
    """⛔ Absent is "nobody looked", never "the model was right"."""
    a = _monitor_finding()

    ov = apply_verdicts([a], {"someone_else": {"verdict": "confirmed"}}, THRESHOLDS)

    assert a.verdict is None
    assert a.verdict_class is None
    assert a.model_class_slug is None
    assert a.withheld_from_deliverable is False
    assert ov.matched == 0


# --------------------------------------------------------------------------- #
# 🔴 the silent no-op — the failure that looks exactly like success
# --------------------------------------------------------------------------- #

def test_an_ORPHANED_join_is_LOUD(caplog):
    """`detection_id` is `uuid4` minted per detect run, so re-running detect
    orphans every adjudication. The overlay then changes nothing — output
    identical to a site nobody has ever reviewed. `loaded` beside `matched` is
    what makes the two distinguishable."""
    a = _monitor_finding()

    with caplog.at_level(logging.WARNING, logger="tnv.verdicts"):
        ov = apply_verdicts(
            [a], {f"stale-{i}": {"verdict": "confirmed"} for i in range(9)},
            THRESHOLDS,
        )

    assert ov.loaded == 9 and ov.matched == 0
    assert ov.orphaned is True
    assert "NONE of them matched" in caplog.text


def test_NO_adjudications_is_not_an_orphaned_join():
    """A site nobody has reviewed is a normal state, not a warning."""
    ov = apply_verdicts([_monitor_finding()], {}, THRESHOLDS)

    assert ov.loaded == 0 and ov.matched == 0
    assert ov.orphaned is False


def test_a_matched_join_is_not_orphaned():
    ov = apply_verdicts([_monitor_finding()],
                        {"d1": {"verdict": "confirmed"}}, THRESHOLDS)

    assert ov.orphaned is False


def test_an_UNKNOWN_verdict_class_is_counted_not_skipped(caplog):
    """⚠️ An operator picking a class the config does not know is vocabulary
    drift between two lists that must agree. A drift that reads as a no-op is
    invisible — so it is counted and logged, and the finding is left alone
    rather than being given a class nobody defined."""
    a = _monitor_finding()

    with caplog.at_level(logging.WARNING, logger="tnv.verdicts"):
        ov = apply_verdicts(
            [a], {"d1": {"verdict": "confirmed",
                         "verdict_class": "cracked_backsheet"}}, THRESHOLDS)

    assert ov.unknown_verdict_classes == {"cracked_backsheet": 1}
    assert ov.reclassified == 0
    assert a.class_slug == "warm_cell_monitor"
    assert "drifted" in caplog.text


# --------------------------------------------------------------------------- #
# robustness — a review file must never break an analyse run
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("rec", [None, "not a dict", 42, [], {}, {"verdict": None}])
def test_a_MALFORMED_record_does_not_raise(rec):
    a = _monitor_finding()

    apply_verdicts([a], {"d1": rec}, THRESHOLDS)

    assert a.class_slug == "warm_cell_monitor"


def test_missing_thresholds_do_not_raise():
    a = _monitor_finding()

    apply_verdicts([a], {"d1": {"verdict": "confirmed",
                                "verdict_class": "bypass_diode"}}, {})

    assert a.class_slug == "warm_cell_monitor"


def test_applying_TWICE_is_stable():
    """`analyze` runs once, but a caller re-running the overlay must not stack
    overrides — the second pass would otherwise record the FIRST override as
    'what the model said'."""
    a = _monitor_finding()
    adj = {"d1": {"verdict": "confirmed", "verdict_class": "bypass_diode"}}

    apply_verdicts([a], adj, THRESHOLDS)
    first = (a.class_slug, a.model_class_slug, a.production_derate)
    apply_verdicts([a], adj, THRESHOLDS)

    assert (a.class_slug, a.model_class_slug, a.production_derate) == first
    assert a.model_class_slug == "warm_cell_monitor", (
        "the second pass overwrote the model's answer with the first override")


# --------------------------------------------------------------------------- #
# the overlay's own report
# --------------------------------------------------------------------------- #

def test_the_overlay_records_WHICH_disagreement(caplog):
    """A single `reclassified` total hides a systematic disagreement. Measured on
    block 087: 256 of 327 are the model saying `single_cell_hotspot` and the
    operator saying `multi_cell_hotspot` — a fact about the detector, not noise,
    and invisible in a total."""
    a, b = _anoms(("d1", 7.1, ["sub_threshold_warm_cell"]),
                  ("d2", 7.2, ["sub_threshold_warm_cell"]))

    ov = apply_verdicts(
        [a, b],
        {"d1": {"verdict": "confirmed", "verdict_class": "bypass_diode"},
         "d2": {"verdict": "confirmed", "verdict_class": "bypass_diode"}},
        THRESHOLDS,
    )

    assert ov.reclassified_by_pair == {"warm_cell_monitor": {"bypass_diode": 2}}


def test_the_overlay_serialises_loaded_beside_matched():
    """It goes onto `summary.json`, not only into a log line: an orphaned join
    has to be visible in the ARTIFACT, not only in whatever console saw the run."""
    ov = apply_verdicts([_monitor_finding()],
                        {"d1": {"verdict": "confirmed"}, "gone": {"verdict": "confirmed"}},
                        THRESHOLDS)
    d = ov.as_dict()

    assert d["loaded"] == 2
    assert d["matched"] == 1
    assert d["orphaned"] is False
    assert set(d) >= {"loaded", "matched", "confirmed", "rejected",
                      "reclassified", "orphaned"}
