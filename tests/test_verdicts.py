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

def test_a_verdict_sets_the_WORK_ORDER():
    """🔴 THE CASE THIS EXISTS FOR. 42 of these on block 087: an operator
    confirmed `bypass_diode` and the deliverable went on calling it a warm cell
    to monitor. What a technician is dispatched to do is the human's call."""
    a = _monitor_finding()

    ov = apply_verdicts([a], {"d1": {"verdict": "confirmed",
                                     "verdict_class": "bypass_diode"}}, THRESHOLDS)

    assert a.class_slug == "bypass_diode"
    assert a.class_name == THRESHOLDS["anomaly_classes"]["bypass_diode"]["label"]
    # the work order — and, since this finding's ΔT sits below the 15 K the
    # diode class begins at, printed as a verification first (#896's words,
    # now on the record every deliverable reads)
    diode = THRESHOLDS["anomaly_classes"]["bypass_diode"]
    assert a.delta_t_c < diode["delta_t_c_min"]
    assert a.recommended_action == (
        "Verify on site; if confirmed: " + diode["default_action"][:1].lower() + diode["default_action"][1:])
    assert "Monitor" not in a.recommended_action
    assert a.class_source == "inspector"
    assert ov.reclassified == 1


def test_a_verdict_does_NOT_set_the_MONEY():
    """🔴 THE DECISION THIS WAS REBUILT ON. A human owns WHAT IT IS; the
    measurement owns HOW BAD IT IS.

    Two measured reasons, either sufficient:

    * lifting the whole config row moves a SEVERITY THRESHOLD by a dropdown
      pick — a 4.72 K anomaly became Medium-High / P1 / "Schedule module
      replacement", against that class's own 20-50 K band and the 10 K IEC
      floor;
    * all 42 diode labels came from ONE 200-item sample of a 4,286-item tier, so
      pricing them as a census is a claim about how many crops someone looked
      at. Review 400 next time and the site's "loss" doubles with nothing
      changing on the ground. `tnv.screening`'s D-SP2 gate exists to stop
      exactly that."""
    a = _monitor_finding()
    before = (a.severity, a.priority, a.production_derate)

    apply_verdicts([a], {"d1": {"verdict": "confirmed",
                                "verdict_class": "bypass_diode"}}, THRESHOLDS)

    assert (a.severity, a.priority, a.production_derate) == before
    assert a.production_derate == 0.0, (
        "the derate followed the class — that is the money, and it is not the "
        "inspector's to move")


def test_the_MODEL_S_CONFIDENCE_does_not_transfer():
    """0.95 was `_confidence_for`'s answer about the class the MODEL chose.
    Beside a human's class it is a number computed for a different question —
    and it reaches the XLSX, the GeoJSON, the KML and the customer web app. The
    platform has no calibrated confidence for a human judgement, so it states
    none rather than inheriting one."""
    a = _monitor_finding()
    assert a.confidence == 0.95

    apply_verdicts([a], {"d1": {"verdict": "confirmed",
                                "verdict_class": "bypass_diode"}}, THRESHOLDS)

    assert a.confidence is None
    assert a.class_source == "inspector"


def test_a_reclassification_OUT_OF_ITS_OWN_BAND_is_counted():
    """⚠️ 50 of the 50 upgrades on block 087 sit outside their new class's ΔT
    band. That is not fifty mistakes — it is one finding about the band or one
    about the vocabulary, and D-BD1 is where it gets settled. It has to be
    visible for that to happen."""
    a = _monitor_finding()          # 7.1 K, vs bypass_diode's configured 15-30

    ov = apply_verdicts([a], {"d1": {"verdict": "confirmed",
                                     "verdict_class": "bypass_diode"}}, THRESHOLDS)

    assert ov.reclassified_out_of_band == 1
    assert ov.reclassified == 1, "counted, not refused"


def test_an_IN_BAND_reclassification_is_not_counted_as_out_of_band():
    """Anti-vacuity: a counter that always fires measures nothing."""
    (a,) = _anoms(("d1", 12.0, ["single_cell"]))

    ov = apply_verdicts([a], {"d1": {"verdict": "confirmed",
                                     "verdict_class": "multi_cell_hotspot"}},
                        THRESHOLDS)

    assert ov.reclassified == 1
    assert ov.reclassified_out_of_band == 0
    # 12 K clears the 10 K multi-cell floor: the inspector's class carries its
    # plain work order, not the verification wording.
    assert a.recommended_action == "Replace module within next O&M window"


def test_the_MODEL_S_answer_is_preserved_not_overwritten():
    """An audit has to be able to ask what the detector said before a human
    touched it — and the review queue must not feed an inspector their own prior
    answer back as the model's."""
    a = _monitor_finding()

    apply_verdicts([a], {"d1": {"verdict": "confirmed",
                                "verdict_class": "bypass_diode"}}, THRESHOLDS)

    assert a.model_class_slug == "warm_cell_monitor"
    assert a.class_slug == "bypass_diode"
    assert a.verdict == "confirmed"
    assert a.verdict_class == "bypass_diode"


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


# --------------------------------------------------------------------------- #
# a "confirmed" that is really a rejection
# --------------------------------------------------------------------------- #

def test_confirming_a_REJECT_severity_class_withholds_rather_than_delivering():
    """🔴 `reflection_artifact` is labelled "(FALSE POSITIVE)" with the action
    "Discard from punch-list", and the operator's confirm-class picker offers
    it. 18 records on block 087 took that path; all 18 score >= 0.5 on the
    artifact rejector and 44% score exactly 1.0 — MORE artifact-like than the
    explicit `rejected/reflection` group. The substance is a rejection.

    Delivering it would print a customer line item saying the finding is a false
    positive, at P3 — because "Reject" is absent from SEVERITY_TO_PRIORITY and
    the lookup falls through, so it would not even look anomalous.

    ⛔ A REFUSAL TO ACT on an uninterpretable input, not a semantic rule. The
    real fix is to remove the class from the picker and re-adjudicate the 18."""
    a = _monitor_finding()

    ov = apply_verdicts([a], {"d1": {"verdict": "confirmed",
                                     "verdict_class": "reflection_artifact"}},
                        THRESHOLDS)

    assert a.withheld_from_deliverable is True
    assert a.class_slug == "warm_cell_monitor", "it must not be reclassified"
    assert ov.ambiguous_reject_confirmations == 1
    assert ov.reclassified == 0


def test_the_picker_S_OWN_no_config_class_is_not_reported_as_drift(caplog):
    """`anomaly_class_catalog` appends `unclassified` itself, so an operator
    choosing it is using a value the platform handed them. Counting it as
    vocabulary drift would seed the only drift detector with a guaranteed false
    positive — and a warning that always fires is a warning nobody reads."""
    import logging

    from tnv.classify import anomaly_class_catalog
    assert "unclassified" in [s for s, _ in anomaly_class_catalog()]
    assert "unclassified" not in THRESHOLDS["anomaly_classes"]

    a = _monitor_finding()
    with caplog.at_level(logging.WARNING, logger="tnv.verdicts"):
        ov = apply_verdicts([a], {"d1": {"verdict": "confirmed",
                                         "verdict_class": "unclassified"}},
                            THRESHOLDS)

    assert ov.no_config_class == 1
    assert ov.unknown_verdict_classes == {}
    assert "drifted" not in caplog.text


# --------------------------------------------------------------------------- #
# the overlay's arithmetic has to close
# --------------------------------------------------------------------------- #

def test_every_matched_verdict_lands_in_exactly_one_bucket():
    """🔑 Anti-vacuity on the overlay's own arithmetic. If a verdict value is
    added and nothing counts it, `matched` silently exceeds the parts and every
    ratio computed from this overlay is wrong."""
    a, b, c, d = _anoms(*[(f"d{i}", 7.1, ["sub_threshold_warm_cell"])
                          for i in range(1, 5)])
    ov = apply_verdicts(
        [a, b, c, d],
        {"d1": {"verdict": "confirmed"}, "d2": {"verdict": "rejected"},
         "d3": {"verdict": "unsure"}, "d4": {"verdict": "typo"}},
        THRESHOLDS,
    )

    assert (ov.confirmed, ov.rejected, ov.unsure, ov.unrecognised) == (1, 1, 1, 1)
    assert ov.matched == 4
    # 🔑 Computed HERE, not read off the property. `accounted_for` hard-coded to
    # True passes any assertion about itself — the check has to be able to
    # disagree with the object it is checking.
    assert ov.matched == ov.confirmed + ov.rejected + ov.unsure + ov.unrecognised
    assert ov.accounted_for is True


def test_the_coverage_call_site_actually_PASSES_the_rejection_count():
    """🔴 The carry, not the classification — the mutant that survived.

    The test above calls `_coverage_statement` directly with the kwarg, so it
    passes just as happily while `analyze.py` hard-codes 0 and every human
    rejection goes on rendering under the stage-gate sentence. This session has
    been bitten by that exact shape three times."""
    import inspect

    import tnv.analyze

    src = inspect.getsource(tnv.analyze.run)
    call = src[src.index("_coverage_statement("):]
    # Cut at the call's own closing paren, not the first ")" — `len(suppressed)`
    # is inside the argument list.
    call = call[:call.index(chr(10) + "    )")]

    assert "operator_rejected_count=verdict_overlay.rejected" in call
    assert "operator_rejected_by_reason=verdict_overlay.rejected_by_reason" in call


def test_an_UNRECOGNISED_verdict_acts_on_nothing():
    a = _monitor_finding()

    apply_verdicts([a], {"d1": {"verdict": "probably?",
                                "verdict_class": "bypass_diode"}}, THRESHOLDS)

    assert a.class_slug == "warm_cell_monitor"
    assert a.withheld_from_deliverable is False


def test_rejection_REASONS_are_counted_for_the_coverage_statement():
    """The report can then say "585 bare ground, 156 solar glint, 26 crop-edge
    artifact" — the most credibility-building sentence available to this
    deliverable, and it costs nothing.

    🔑 A reason-less rejection keys under None rather than being folded in: a
    suppression nobody had to justify must be visible as that."""
    a, b, c = _anoms(*[(f"d{i}", 7.1, ["sub_threshold_warm_cell"])
                       for i in range(1, 4)])
    ov = apply_verdicts(
        [a, b, c],
        {"d1": {"verdict": "rejected", "rejection_reason": "ground"},
         "d2": {"verdict": "rejected", "rejection_reason": "ground"},
         "d3": {"verdict": "rejected"}},
        THRESHOLDS,
    )

    assert ov.rejected_by_reason == {"ground": 2, None: 1}
    assert ov.as_dict()["rejected_by_reason"] == {"ground": 2, "None": 1}


def test_the_coverage_statement_does_not_blame_the_stage_gate_for_a_human():
    """🔴 A human rejection rendered under "Detected by a component that has not
    completed validation" is a FALSE statement, in the one report section
    written to prevent false statements. The three withholding causes are
    completely different claims and the strongest of them read as the weakest."""
    from tnv.analyze import _coverage_statement

    class _A:
        def __init__(self, c): self.class_slug = c

    cov = _coverage_statement(
        [_A("single_cell_hotspot")], [_A("warm_cell_monitor")],
        operator_rejected_count=767,
        operator_rejected_by_reason={"ground": 585, "reflection": 156, "edge": 26},
    )

    assert cov["operator_rejected_count"] == 767
    assert cov["operator_rejected_by_reason"]["ground"] == 585
    assert "inspector" in cov["operator_rejected_reason"]
    assert "validation" not in cov["operator_rejected_reason"]
    # ...and the stage-gate reason is still its own, distinct sentence.
    assert cov["withheld_reason"] != cov["operator_rejected_reason"]


def test_no_rejections_means_no_rejection_sentence():
    """None, not an empty string: a reason that renders when nothing was
    rejected would claim an inspector dismissed findings on a site nobody
    reviewed."""
    from tnv.analyze import _coverage_statement

    class _A:
        def __init__(self, c): self.class_slug = c

    cov = _coverage_statement([_A("x")], [_A("y")])

    assert cov["operator_rejected_count"] == 0
    assert cov["operator_rejected_reason"] is None


# --------------------------------------------------------------------------- #
# the join has to survive a detect re-run
#
# 🔴 `detection_id` is `uuid4`, minted fresh every detect run, and `tnv run`,
# the GUI Process worker and `full_pipeline_worker` ALL re-run detect
# immediately before analyse. Measured on a 60-frame re-run of block 087:
#     detection_id stable    0/102
#     module_id    stable  101/101      <- frame_key is content-addressed
# Without the fallback this whole feature is a no-op in every one-click flow.
# --------------------------------------------------------------------------- #

def _with_module(mid, dt=7.1):
    from tnv.classify import RawAnomaly

    (a,) = classify([RawAnomaly(id="orig", lat=31.9, lon=-102.1, delta_t_c=dt,
                                pattern_hints=["sub_threshold_warm_cell"],
                                module_id=mid)])
    assert a.module_id == mid, "module_id must survive classification"
    return a


def test_a_verdict_survives_a_detect_RERUN():
    """The id it was recorded against no longer exists; the module does."""
    a = _with_module("sha12abc:r0m7")

    ov = apply_verdicts(
        [a],
        {"a-brand-new-uuid": {"verdict": "confirmed",
                              "verdict_class": "bypass_diode",
                              "module_id": "sha12abc:r0m7"}},
        THRESHOLDS,
    )

    assert a.class_slug == "bypass_diode"
    assert ov.matched == 1
    assert ov.matched_by_module_id == 1
    assert ov.orphaned is False


def test_detection_id_is_still_the_PRIMARY_key():
    """The fallback is a fallback. Within a run the exact key is right, and a
    `module_id` that disagrees must not steal the match."""
    a = _with_module("sha12abc:r0m7")
    a.id = "still-here"

    ov = apply_verdicts(
        [a],
        {"still-here": {"verdict": "confirmed", "verdict_class": "bypass_diode",
                        "module_id": "sha12abc:r0m7"}},
        THRESHOLDS,
    )

    assert ov.matched == 1
    assert ov.matched_by_module_id == 0


def test_an_AMBIGUOUS_module_id_is_refused_not_guessed():
    """🔴 Two observations of the same module in one run. Attaching the verdict
    to whichever came first would put a wrong class on a real finding, silently
    — worse than not matching at all."""
    a, b = _with_module("dup:r0m7"), _with_module("dup:r0m7")
    a.id, b.id = "a", "b"

    ov = apply_verdicts(
        [a, b],
        {"gone": {"verdict": "confirmed", "verdict_class": "bypass_diode",
                  "module_id": "dup:r0m7"}},
        THRESHOLDS,
    )

    assert ov.matched == 0
    assert ov.ambiguous_module_ids == 1
    assert a.class_slug == "warm_cell_monitor"
    assert b.class_slug == "warm_cell_monitor"


def test_a_verdict_with_NO_module_id_still_orphans_loudly(caplog):
    """Verdicts recorded before the stamp shipped cannot be recovered, and that
    has to stay visible rather than reading as an unreviewed site."""
    import logging

    a = _with_module("sha12abc:r0m7")

    with caplog.at_level(logging.WARNING, logger="tnv.verdicts"):
        ov = apply_verdicts([a], {"gone": {"verdict": "confirmed"}}, THRESHOLDS)

    assert ov.matched == 0
    assert ov.orphaned is True
    assert "NONE of them matched" in caplog.text


def test_the_save_path_stamps_the_module_id_itself(tmp_path):
    """🔑 Stamped in `save_adjudications`, not at each call site — a convention
    you must remember is a convention that gets forgotten. The operator panel
    does not have to know this key exists."""
    import json

    from tnv.review_queue import load_adjudications, save_adjudications

    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "solar_detections.json").write_text(json.dumps([
        {"detection_id": "d1", "module_id": "sha12abc:r0m7"},
    ]), encoding="utf-8")

    save_adjudications(tmp_path, {"d1": {"verdict": "confirmed"}})

    assert load_adjudications(tmp_path)["d1"]["module_id"] == "sha12abc:r0m7"


def test_the_save_path_never_OVERWRITES_an_existing_module_id(tmp_path):
    """The stamp records which module the operator was LOOKING AT. A later
    detect run that re-keys the crop grid — which the pending registration fix
    does exactly — must not silently rewrite that history."""
    import json

    from tnv.review_queue import load_adjudications, save_adjudications

    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "solar_detections.json").write_text(json.dumps([
        {"detection_id": "d1", "module_id": "REKEYED:r9m9"},
    ]), encoding="utf-8")

    save_adjudications(tmp_path, {"d1": {"verdict": "confirmed",
                                         "module_id": "original:r0m7"}})

    assert load_adjudications(tmp_path)["d1"]["module_id"] == "original:r0m7"


def test_a_save_still_works_with_no_detections_file(tmp_path):
    """Best-effort: a missing solar_detections.json must never cost a save of
    irreplaceable human judgement."""
    from tnv.review_queue import load_adjudications, save_adjudications

    save_adjudications(tmp_path, {"d1": {"verdict": "confirmed"}})

    assert load_adjudications(tmp_path)["d1"]["verdict"] == "confirmed"



def test_the_module_docstring_does_not_claim_a_verdict_moves_the_MONEY():
    """⛔ The docstring said a confirmed verdict mutates `severity` and
    `production_derate`. The code explicitly refuses to — that refusal is the
    whole point of the D-BD3 rebuild, after an earlier build let a dropdown turn
    a 4.72 K anomaly into "Schedule module replacement".

    A stale docstring is not cosmetic here: it is the first thing a developer
    reads before changing this file, and it described the defect the file was
    rebuilt to remove. Asserted against the CODE's own contract rather than a
    fixed string.
    """
    import tnv.verdicts as V

    doc = V.__doc__ or ""
    fn_doc = V.apply_verdicts.__doc__ or ""
    combined = doc + fn_doc

    assert "does NOT move ``severity``" in fn_doc or "does NOT move `severity`" in fn_doc, (
        "the contract must be stated, not merely implied by omission")
    # The mutation list must not name the three fields the code leaves alone.
    head = fn_doc.split("⛔")[0]
    for field in ("severity", "production_derate", "priority"):
        assert f"``{field}``" not in head, (
            f"the docstring lists {field} among the fields a verdict mutates, "
            f"but `apply_verdicts` deliberately leaves it on the measurement")


# --------------------------------------------------------------------------- #
# grid_join_decision — the ONE rule, extracted 2026-08-30 so `tnv.screening`
# could not grow a second copy of it.
# --------------------------------------------------------------------------- #

def _gv(sem="1.2.0", tail="dims:1002x2008+gsd:0.894+gap:0.0"):
    return f"cropgrid-{sem}+{tail}"


def test_UNGATED_when_neither_side_records_a_grid():
    """🔴 Measured 2026-08-30: this is 100% of block 087 — 5,837 detections and
    1,427 adjudications, all produced before grid stamping shipped. The guard
    has never once been exercised on real data, and its silence was reading as
    approval."""
    from tnv.verdicts import GRID_JOIN_UNGATED, grid_join_decision
    assert grid_join_decision(None, None, {}) == GRID_JOIN_UNGATED


def test_UNGATED_is_distinct_from_SAME():
    """"the grids agree" and "nobody recorded a grid" must not be one value."""
    from tnv.verdicts import GRID_JOIN_SAME, GRID_JOIN_UNGATED, grid_join_decision
    assert grid_join_decision(_gv(), _gv(), {}) == GRID_JOIN_SAME
    assert GRID_JOIN_SAME != GRID_JOIN_UNGATED


def test_a_changed_TAIL_is_stale_even_across_a_declared_transition():
    """dims/gsd/gap move which module gets `index_in_row`. No content argument
    survives an identity change, so the stamp cannot rescue it."""
    from tnv.verdicts import GRID_JOIN_STALE, grid_join_decision
    assert grid_join_decision(
        _gv("1.1.0"), _gv("1.2.0", "dims:1130x2280+gsd:1.0+gap:0.0"),
        {"content_invariant_through": "1.2.0"}) == GRID_JOIN_STALE


def test_an_undeclared_transition_fails_CLOSED():
    from tnv.verdicts import GRID_JOIN_STALE, grid_join_decision
    assert grid_join_decision(_gv("1.2.0"), _gv("9.9.9"),
                              {"content_invariant_through": "9.9.9"}) == GRID_JOIN_STALE


def test_a_declared_transition_still_needs_the_stamp():
    from tnv.verdicts import GRID_JOIN_CARRY, GRID_JOIN_STALE, grid_join_decision
    assert grid_join_decision(_gv("1.1.0"), _gv("1.2.0"), {}) == GRID_JOIN_STALE
    assert grid_join_decision(_gv("1.1.0"), _gv("1.2.0"),
                              {"content_invariant_through": "1.2.0"}) == GRID_JOIN_CARRY
