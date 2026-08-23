"""Artifact suppression: the gate, and the several ways it must decline to fire.

The failure mode here is invisible by construction. A suppressed finding is not
shown to anyone, so a gate that fires when it should not looks exactly like a
clean site — there is no surface on which the mistake appears. Every test below
is really about the gate REFUSING to suppress unless it has a measured reason.
"""
from __future__ import annotations

import importlib
import json
from types import SimpleNamespace

import pytest

# 🔑 `ml.inference.solar.thermal` re-exports a `detect` FUNCTION, which shadows
# the submodule of the same name in the package namespace — so both
# `import ...detect as m` and a monkeypatch target STRING resolve to the
# function and fail with "has no attribute _get_artifact_rejector".
# import_module returns the module object itself.
detect_mod = importlib.import_module("ml.inference.solar.thermal.detect")
from tnv import suppression
from tnv.suppression import (
    SUPPRESSION_REAL_DEFECT_COST,
    THRESHOLD_KEY,
    annotate,
    is_suppressed,
    suppression_threshold,
)


@pytest.fixture(autouse=True)
def _reset_warn_latch():
    suppression._warned_no_threshold = False
    yield
    suppression._warned_no_threshold = False


def _anom(id_: str):
    return SimpleNamespace(id=id_, withheld_from_deliverable=False)


# --------------------------------------------------------------------------- #
# is_suppressed
# --------------------------------------------------------------------------- #

def test_score_at_or_above_the_threshold_is_suppressed():
    assert is_suppressed(0.90, 0.90) is True
    assert is_suppressed(0.95, 0.90) is True


def test_score_below_the_threshold_is_kept():
    assert is_suppressed(0.89, 0.90) is False


def test_no_threshold_keeps_everything():
    """The gate is inert without a measured threshold — it does not fall back
    to a default, because there is no defensible default for this."""
    assert is_suppressed(0.99, None) is False


@pytest.mark.parametrize("threshold", [0.50, 0.0])
def test_an_unscored_finding_is_kept(threshold):
    """🔴 A finding the rejector could not score must never be read as
    'certainly an artifact'. None coerced to a number is how a missing
    measurement turns into a verdict.

    The 0.0 case is the one with teeth. Coercing None to 0.0 leaves it below any
    POSITIVE threshold, so an assertion at 0.50 alone cannot tell the two
    implementations apart — a mutant doing exactly that survived it. At a
    threshold of 0.0 the coercion suppresses and the absent-score branch does
    not, which is the whole distinction."""
    assert is_suppressed(None, threshold) is False


# --------------------------------------------------------------------------- #
# suppression_threshold
# --------------------------------------------------------------------------- #

def test_threshold_is_none_when_the_model_carries_none(monkeypatch, caplog):
    """A checkpoint carrying no threshold must leave the gate inert.

    ⚠️ No longer "today's real path": since 2026-08-23 the shipped checkpoint
    DOES carry one (0.7343239124519392, re-derived at the 10% cost). This still
    guards the inert path, which is the correct behaviour for any model nobody
    has measured a cutoff for."""
    monkeypatch.setattr(
        detect_mod, "_get_artifact_rejector",
        lambda: SimpleNamespace(),  # a rejector with no threshold attribute
    )
    with caplog.at_level("WARNING"):
        assert suppression_threshold() is None
    assert "ARTIFACT SUPPRESSION IS INERT" in caplog.text
    # The warning must name the cost decision so the reader knows what to measure.
    assert "10%" in caplog.text


def test_the_inert_warning_fires_once_not_per_finding(monkeypatch, caplog):
    monkeypatch.setattr(
        detect_mod, "_get_artifact_rejector", lambda: SimpleNamespace()
    )
    with caplog.at_level("WARNING"):
        for _ in range(20):
            suppression_threshold()
    assert caplog.text.count("ARTIFACT SUPPRESSION IS INERT") == 1


def test_threshold_is_read_from_the_model(monkeypatch):
    monkeypatch.setattr(
        detect_mod, "_get_artifact_rejector",
        lambda: SimpleNamespace(**{THRESHOLD_KEY: 0.73}),
    )
    assert suppression_threshold() == pytest.approx(0.73)


def test_absent_rejector_means_no_suppression(monkeypatch):
    monkeypatch.setattr(detect_mod, "_get_artifact_rejector", lambda: None)
    assert suppression_threshold() is None


def test_a_broken_model_does_not_take_down_analysis(monkeypatch, caplog):
    def boom():
        raise RuntimeError("corrupt joblib")

    monkeypatch.setattr(detect_mod, "_get_artifact_rejector", boom)
    with caplog.at_level("ERROR"):
        assert suppression_threshold() is None
    assert "suppression is OFF" in caplog.text


def test_a_non_numeric_threshold_is_refused(monkeypatch, caplog):
    monkeypatch.setattr(
        detect_mod, "_get_artifact_rejector",
        lambda: SimpleNamespace(**{THRESHOLD_KEY: "aggressive"}),
    )
    with caplog.at_level("WARNING"):
        assert suppression_threshold() is None
    assert "not a number" in caplog.text


def test_the_cost_is_the_decision_that_was_made():
    """Pinned deliberately: changing it changes what a customer is told about
    their site, and needs the held-out measurement that set it.

    Moved 0.05 -> 0.10 on 2026-08-23. This pin caught the change, which is what
    it is for — the 5% figure had been chosen against STALE scores where it
    appeared to buy 84.1% of artifacts; on re-scored data it bought 37.1%, while
    10% bought 95.2%. Owner re-decided. Do not adjust this to match the code
    without the held-out measurement behind it."""
    assert SUPPRESSION_REAL_DEFECT_COST == 0.10


# --------------------------------------------------------------------------- #
# annotate
# --------------------------------------------------------------------------- #

def test_annotate_suppresses_nothing_without_a_threshold(monkeypatch):
    monkeypatch.setattr(suppression, "suppression_threshold", lambda: None)
    anoms = [_anom("a"), _anom("b")]

    kept, suppressed = annotate(anoms, {"a": 0.99, "b": 0.99})

    assert [a.id for a in kept] == ["a", "b"]
    assert suppressed == []


def test_annotate_splits_on_the_threshold(monkeypatch):
    monkeypatch.setattr(suppression, "suppression_threshold", lambda: 0.80)
    anoms = [_anom("keep"), _anom("drop"), _anom("edge")]

    kept, suppressed = annotate(
        anoms, {"keep": 0.10, "drop": 0.95, "edge": 0.80}
    )

    assert [a.id for a in kept] == ["keep"]
    assert sorted(a.id for a in suppressed) == ["drop", "edge"]


def test_annotate_keeps_anomalies_with_no_score(monkeypatch):
    monkeypatch.setattr(suppression, "suppression_threshold", lambda: 0.50)
    anoms = [_anom("scored"), _anom("unscored")]

    kept, suppressed = annotate(anoms, {"scored": 0.99})

    assert [a.id for a in kept] == ["unscored"]
    assert [a.id for a in suppressed] == ["scored"]


# --------------------------------------------------------------------------- #
# the score join
# --------------------------------------------------------------------------- #

def test_scores_are_joined_from_the_detection_records(tmp_path):
    from tnv.analyze import _index_artifact_scores

    (tmp_path / "solar_detections.json").write_text(
        json.dumps([
            {"detection_id": "d1", "artifact_score": 0.42},
            {"detection_id": "d2", "artifact_score": 0.91},
            {"detection_id": "d3"},                      # scored by nothing
            {"artifact_score": 0.5},                     # no id
            "not a dict",
        ]),
        encoding="utf-8",
    )

    scores, versions = _index_artifact_scores(tmp_path)
    assert scores == {"d1": 0.42, "d2": 0.91}
    # The version travels WITH the score, so a stale record can be spotted.
    assert set(versions) == {"d1", "d2"}


@pytest.mark.parametrize("body", ["", "{}", "null", "not json at all"])
def test_a_missing_or_malformed_record_file_scores_nothing(tmp_path, body):
    """An unreadable file must yield NO scores, which means everything is kept.
    The opposite - treating unreadable as suppressible - would silently empty a
    deliverable."""
    from tnv.analyze import _index_artifact_scores

    if body:
        (tmp_path / "solar_detections.json").write_text(body, encoding="utf-8")
    assert _index_artifact_scores(tmp_path) == ({}, {})


# --------------------------------------------------------------------------- #
# count_suppressible — what promotion would cost
#
# `annotate` runs on the DELIVERED set, which is a handful of uniform-stack
# outages while the detector is -candidate. The 2026-08-19 end-to-end run
# delivered 3 findings and stage-withheld 5,834: the gate suppressed nothing and
# had processed 3 items in its life. This counts the rest without withholding
# them, so promotion day is not the first time it runs at scale.
# --------------------------------------------------------------------------- #

def test_count_suppressible_counts_without_suppressing(monkeypatch):
    monkeypatch.setattr(suppression, "suppression_threshold", lambda: 0.80)
    anoms = [_anom("a"), _anom("b"), _anom("c")]

    n = suppression.count_suppressible(anoms, {"a": 0.95, "b": 0.10, "c": 0.99})

    assert n == 2
    # Nothing was mutated — this is a measurement, not an action.
    assert all(a.withheld_from_deliverable is False for a in anoms)


def test_count_suppressible_is_none_when_the_gate_is_inert(monkeypatch):
    """🔴 None, not 0. "Not measured" must never render as "nothing would be
    suppressed" — that is a missing measurement dressed as a reassuring result."""
    monkeypatch.setattr(suppression, "suppression_threshold", lambda: None)

    assert suppression.count_suppressible([_anom("a")], {"a": 0.99}) is None


def test_count_suppressible_ignores_unscored_findings(monkeypatch):
    monkeypatch.setattr(suppression, "suppression_threshold", lambda: 0.50)

    n = suppression.count_suppressible([_anom("x"), _anom("y")], {"x": 0.99})

    assert n == 1


# --------------------------------------------------------------------------- #
# usable_scores — a score is only valid for the model that produced it
#
# The threshold/model pairing was enforced when the model was TRAINED and not
# when scores were READ. `artifact_score` was persisted with no record of which
# rejector made it, so a backfilled record looked identical to a fresh one.
# Measured 2026-08-20: the same 4,286 monitor-tier detections gave 42%
# suppression freshly scored and 20% from backfilled records — a 22-point swing
# with nothing on the record to reveal it.
# --------------------------------------------------------------------------- #

def test_scores_from_the_current_rejector_are_kept(monkeypatch):
    monkeypatch.setattr(suppression, "scoring_version", lambda: "rej-0.3.0")

    out = suppression.usable_scores(
        {"a": 0.9, "b": 0.1}, {"a": "rej-0.3.0", "b": "rej-0.3.0"}
    )

    assert out == {"a": 0.9, "b": 0.1}


def test_scores_from_a_different_rejector_are_dropped(monkeypatch, caplog):
    monkeypatch.setattr(suppression, "scoring_version", lambda: "rej-0.3.0")

    with caplog.at_level("WARNING"):
        out = suppression.usable_scores(
            {"fresh": 0.9, "stale": 0.9}, {"fresh": "rej-0.3.0", "stale": "rej-0.2.0"}
        )

    assert out == {"fresh": 0.9}
    assert "different rejector" in caplog.text
    assert "Re-run detect" in caplog.text


def test_unattributed_scores_are_dropped(monkeypatch):
    """🔴 A score with no version predates the stamp, so it cannot be SHOWN to
    match. "Probably fine" is not a basis for withholding a finding from a
    customer."""
    monkeypatch.setattr(suppression, "scoring_version", lambda: "rej-0.3.0")

    assert suppression.usable_scores({"a": 0.9}, {"a": None}) == {}
    assert suppression.usable_scores({"a": 0.9}, {}) == {}


def test_no_loaded_rejector_means_no_usable_scores(monkeypatch):
    """Nothing to compare against, so nothing can be trusted to match."""
    monkeypatch.setattr(suppression, "scoring_version", lambda: None)

    assert suppression.usable_scores({"a": 0.9}, {"a": "rej-0.3.0"}) == {}
