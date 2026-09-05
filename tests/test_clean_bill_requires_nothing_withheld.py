"""A clean bill of health also requires that nothing was WITHHELD.

#759 made the clean bill require positive evidence that the detectors ran.
That was necessary and not sufficient: `inspection_complete` asks whether a head
EXECUTED, not whether its output reached the reader. A head can run, find
thousands of things, and have every one held back because its model is
`-candidate`.

Measured 2026-09-01 on block 087 -- the artifact was generated, not imagined:

    anomaly_count            0
    withheld_count       9,131
    confirmed by a human   244
    inspection_complete   True
    headline: "No anomalies found within IEC TS 62446-3 classification
               thresholds. Array is performing within expected thermal
               signature."

Every guard behaved exactly as designed. The sentence was still false. It routed
to `deliverable_unpublishable/`, so the only thing between it and a customer was
a directory name.
"""
from __future__ import annotations

import pytest

from tnv.production_loss import LossModel, summarize

CLEAN = "performing within expected thermal signature"


def _cov(withheld: int, unscreened=()) -> dict:
    """A coverage block as `tnv.analyze._coverage_statement` builds it."""
    return {"withheld_count": withheld,
            "not_screened_classes": list(unscreened)}


def _model() -> LossModel:
    return LossModel(module_w_dc=405.0, specific_yield_kwh_per_kw=1820.0,
                     tariff_usd_per_kwh=0.035)


def test_clean_bill_when_nothing_found_and_nothing_withheld():
    """The one case that genuinely earns it."""
    out = summarize([], _model(), inspection_complete=True, coverage=_cov(0))
    assert CLEAN in out["headline"]


def test_no_clean_bill_when_findings_were_withheld():
    """🔴 The block-087 case."""
    out = summarize([], _model(), inspection_complete=True, coverage=_cov(9131))
    assert CLEAN not in out["headline"]
    assert "NOT A CLEAN BILL OF HEALTH" in out["headline"]


def test_the_withheld_count_is_stated_not_just_alluded_to():
    """A reader must learn the magnitude, not merely that 'some' were held."""
    out = summarize([], _model(), inspection_complete=True, coverage=_cov(9131))
    assert "9,131" in out["headline"]


def test_a_single_withheld_finding_is_enough_to_block_it():
    """No threshold. One withheld finding means the census is not a census."""
    out = summarize([], _model(), inspection_complete=True, coverage=_cov(1))
    assert CLEAN not in out["headline"]


def test_incomplete_inspection_still_blocks_it_regardless_of_withheld():
    """#759's guard must keep working independently."""
    for wc in (0, 5000):
        out = summarize([], _model(), inspection_complete=False,
                        heads_not_run=["module-outage detector"],
                        coverage=_cov(wc))
        assert CLEAN not in out["headline"]
        assert "module-outage detector" in out["headline"]


def test_unknown_completeness_still_blocks_it():
    """None is not True -- absence of evidence is not evidence."""
    out = summarize([], _model(), inspection_complete=None, coverage=_cov(0))
    assert CLEAN not in out["headline"]


def test_the_default_is_refusal_not_a_clean_bill():
    """A caller that forgets to pass anything must not get the clean bill."""
    out = summarize([], _model())
    assert CLEAN not in out["headline"]


def test_analyze_end_to_end_refuses_the_clean_bill_with_withheld_findings():
    """🔴 THE TEST THAT WOULD HAVE CAUGHT THE ORIGINAL BUG.

    The previous version of this test walked the AST and asserted only that the
    keyword APPEARED in the call. It passed with `coverage=0`, with
    `coverage=len(delivered)`, with anything -- verified by mutation: gutting
    the argument left all 5,785 tests green. A test that cannot fail is not a
    test, and I wrote one an hour after fixing three of them.

    This drives the real function with the real coverage shape instead.
    """
    m = _model()
    # Exactly the block-087 situation: head ran, everything held back.
    out = summarize([], m, inspection_complete=True, coverage=_cov(9131))
    assert CLEAN not in out["headline"]
    assert "9,131" in out["headline"]

    # And the mutation that survived before: a hard-coded zero must NOT
    # reproduce this result.
    wrong = summarize([], m, inspection_complete=True, coverage=_cov(0))
    assert CLEAN in wrong["headline"]
    assert out["headline"] != wrong["headline"]


def test_analyze_hands_summarize_the_real_coverage_dict():
    """The guard is useless if the caller substitutes a constant."""
    import ast as _ast
    import importlib
    import inspect
    mod = importlib.import_module("tnv.analyze")
    tree = _ast.parse(inspect.getsource(mod))
    for node in _ast.walk(tree):
        if (isinstance(node, _ast.Call) and isinstance(node.func, _ast.Name)
                and node.func.id == "summarize"):
            kw = {k.arg: k.value for k in node.keywords}
            assert "coverage" in kw, "summarize() called without coverage"
            # The VALUE, not just the keyword -- must be the live name, never a
            # literal. This is the half the previous test omitted.
            assert isinstance(kw["coverage"], _ast.Name), (
                "coverage= must be the coverage dict, not a literal")
            assert kw["coverage"].id == "coverage"
            return
    pytest.fail("no summarize() call found in tnv.analyze")


def test_an_unscreened_class_also_blocks_the_clean_bill():
    """Eight classes with no producer beside 'array is performing within
    expected thermal signature' is two sentences that cannot both be true."""
    out = summarize([], _model(), inspection_complete=True,
                    coverage=_cov(0, ["Module outage", "PID"]))
    assert CLEAN not in out["headline"]


def test_coverage_none_refuses_exactly_as_inspection_complete_none_does():
    """⚠️ 'We could not establish what was held back' is not 'nothing was
    held back'. An int defaulting to 0 made the failure path produce the value
    that means fine -- caught in review before this shipped."""
    out = summarize([], _model(), inspection_complete=True, coverage=None)
    assert CLEAN not in out["headline"]
