"""A clean bill of health must require positive evidence that we looked.

`summarize` printed "Array is performing within expected thermal signature"
whenever nothing was classified -- including when a detector silently
contributed nothing.

Block 085 is the real case. It was analysed 2026-07-30, one day BEFORE
`uniform_anomaly.py` was committed. Its `detect_summary.json` has no
`uniform_warm` key and no `uniform_anomaly` in `model_versions`. Its zero
outages was never a measurement, and for a month it read as one.
"""

from __future__ import annotations

import json

import pytest

from tnv.analyze import _read_detect_summary, inspection_completeness
from tnv.classify import ClassifiedAnomaly
from tnv.production_loss import LossModel, summarize

_LM = LossModel(module_w_dc=405, specific_yield_kwh_per_kw=1800,
                tariff_usd_per_kwh=0.05, performance_ratio=0.83)

_CLEAN = "performing within expected thermal signature"
_NOT_CLEAN = "THIS IS NOT A CLEAN BILL OF HEALTH"


# --------------------------------------------------------------------------- #
# the headline
# --------------------------------------------------------------------------- #

def test_a_clean_bill_is_issued_when_every_head_provably_ran():
    h = summarize([], _LM, inspection_complete=True,
        # explicit: this fixture asserts nothing was held back
        coverage={"withheld_count": 0, "not_screened_classes": []})["headline"]
    assert _CLEAN in h
    assert _NOT_CLEAN not in h


def test_UNKNOWN_completeness_does_NOT_produce_a_clean_bill():
    """🔴 The load-bearing one. Absence of evidence that every head ran is not
    evidence that they did. `None` must refuse as firmly as `False`."""
    h = summarize([], _LM, inspection_complete=None)["headline"]
    assert _CLEAN not in h
    assert _NOT_CLEAN in h
    assert "could not be established" in h


def test_the_DEFAULT_refuses_the_clean_bill():
    """A caller that forgets to pass anything must not get the clean bill by
    omission -- the failure path must not emit the value that means fine."""
    assert _CLEAN not in summarize([], _LM)["headline"]


def test_a_head_that_did_not_run_is_NAMED_in_the_headline():
    h = summarize([], _LM, inspection_complete=False,
                  heads_not_run=["module-outage / dead-string detector"])["headline"]
    assert _NOT_CLEAN in h
    assert "module-outage / dead-string detector" in h
    assert _CLEAN not in h


def test_the_incomplete_headline_warns_against_drawing_a_conclusion():
    h = summarize([], _LM, inspection_complete=False, heads_not_run=["x"])["headline"]
    assert "No conclusion should be drawn" in h


def test_findings_present_is_unaffected_by_completeness():
    """The gate only guards the EMPTY case. A run with findings reports them
    the same way regardless."""
    a = ClassifiedAnomaly(
        id="a", lat=31.9, lon=-102.1, delta_t_c=12.0, class_slug="single_cell_hotspot",
        class_name="Single cell hotspot", severity="High", priority="P1",
        recommended_action="inspect", production_derate=1.0,
        confidence=0.9, address="INV-03 / STR-12",
    )
    for complete in (True, False, None):
        h = summarize([a], _LM, inspection_complete=complete)["headline"]
        assert "anomalies identified" in h
        assert _CLEAN not in h


# --------------------------------------------------------------------------- #
# inspection_completeness
# --------------------------------------------------------------------------- #

def test_a_summary_with_a_uniform_block_is_complete():
    assert inspection_completeness({"uniform_warm": {"n_reported": 0}}) == (True, [])


def test_an_ABSENT_uniform_key_is_incomplete():
    """Block 085: the head did not exist in the build that produced the run."""
    complete, missing = inspection_completeness({"detection_count": 3366})
    assert complete is False
    assert missing == ["module-outage / dead-string detector"]


def test_a_NULL_uniform_block_is_incomplete():
    """The head was skipped, or its post-pass raised. Same customer-facing
    consequence as never having existed."""
    assert inspection_completeness({"uniform_warm": None})[0] is False


def test_no_detect_summary_is_UNKNOWN_not_complete():
    """The Terra / hand-crafted path ran no in-house detector. That is not the
    same as running one and finding nothing."""
    assert inspection_completeness(None) == (None, [])
    assert inspection_completeness("nonsense") == (None, [])


def test_a_zero_report_count_is_still_COMPLETE():
    """An honest zero must survive. The head ran, examined modules, reported
    nothing -- that IS a clean bill and must not be downgraded."""
    complete, missing = inspection_completeness(
        {"uniform_warm": {"n_observations": 8172, "n_clusters": 65, "n_reported": 0}})
    assert (complete, missing) == (True, [])


# --------------------------------------------------------------------------- #
# end to end on a real artifact shape
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("summary,expect_clean", [
    ({"uniform_warm": {"n_reported": 0}}, True),      # ran, found nothing
    ({"detection_count": 3366}, False),                # block 085
    ({"uniform_warm": None}, False),                   # crashed / skipped
])
def test_the_headline_follows_the_artifact(tmp_path, summary, expect_clean):
    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "detect_summary.json").write_text(
        json.dumps(summary), encoding="utf-8")
    complete, missing = inspection_completeness(_read_detect_summary(tmp_path))
    # ⚠️ An explicit empty coverage block: this parametrisation varies the
    # DETECT summary only, so it must hold the withheld/unscreened dimension
    # fixed. Passing nothing would route every case to the refusal branch and
    # the test would pass for the wrong reason.
    h = summarize([], _LM, inspection_complete=complete, heads_not_run=missing,
                  coverage={"withheld_count": 0,
                            "not_screened_classes": []})["headline"]
    assert (_CLEAN in h) is expect_clean
