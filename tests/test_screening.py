"""Tests for tnv.screening — the triage deliverable.

The whole value of this product is what it REFUSES to say, so most of these test
absences: no count, no dollar figure, no implied completeness, no superlative.
"""

from __future__ import annotations

import pytest

from tnv.screening import (
    DELIVERABLE_STAGES,
    FORBIDDEN_FIELDS,
    assert_deliverable_stage,
    is_deliverable_stage,
    ScreeningClaimError,
    ScreeningEntry,
    assert_no_money_or_count,
    rank_confirmed,
    render_screening_report,
    write_screening_export,
)

_NLF = ["cracked glass — no detector exists for this class",
        "junction-box faults — never produced by any flight"]

#: What block 087's findings actually carry. The whole product ships
#: `-candidate` detections under a narrower claim, so the fixture must be one.
_CANDIDATE_MV = "hotspot_unet-0.4.0-candidate+segment:module_segmenter-0.2.0-prod"
_SCAFFOLD_MV = "submodule_geometry-0.1.0-scaffold+segment:module_segmenter-0.2.0-prod"


def _entry(rank=1, **kw):
    base = dict(
        rank=rank, detection_id=f"d{rank}", model_version=_CANDIDATE_MV,
        verdict_class="single_cell_hotspot",
        delta_t_c=12.5, lat=31.9, lon=-102.1, address="INV-03 / STR-12",
        recommended_action="inspect", thermal_thumbnail=None,
    )
    base.update(kw)
    return ScreeningEntry(**base)


# --------------------------------------------------------------------------- #
# the money / count gate
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("field", FORBIDDEN_FIELDS)
def test_every_forbidden_field_raises(field):
    with pytest.raises(ScreeningClaimError, match=field):
        assert_no_money_or_count([{"rank": 1, field: 123.0}])


def test_a_ZERO_loss_still_raises():
    """🔴 Checked for PRESENCE, not truthiness. `$0.00 estimated loss` is still a
    loss claim, and `0 findings` is still a count — both tell the customer the
    platform measured something it did not."""
    with pytest.raises(ScreeningClaimError):
        assert_no_money_or_count([{"annual_revenue_loss_usd": 0.0}])
    with pytest.raises(ScreeningClaimError):
        assert_no_money_or_count([{"anomaly_count": 0}])


def test_a_None_valued_field_is_fine():
    assert_no_money_or_count([{"annual_loss_usd": None, "rank": 1}])


def test_clean_rows_pass():
    assert_no_money_or_count([{"rank": 1, "delta_t_c": 12.5}])


def test_the_gate_runs_BEFORE_anything_is_written(tmp_path):
    """A file that exists is a file that can be sent. The check must precede the
    write, not follow it."""
    from dataclasses import dataclass

    @dataclass(frozen=True)
    class _Tainted(ScreeningEntry):
        annual_loss_usd: float = 99.0

    with pytest.raises(ScreeningClaimError):
        write_screening_export(
            tmp_path, [_Tainted(**{**_entry().__dict__})],
            site_name="S", flight_date="2026-08-25",
            not_looked_for=_NLF, reviewed_count=10,
        )
    assert not (tmp_path / "deliverable_unpublishable").exists()


# --------------------------------------------------------------------------- #
# ranking
# --------------------------------------------------------------------------- #

def _fixtures():
    adj = {
        "a": {"verdict": "confirmed", "verdict_class": "bypass_diode"},
        "b": {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"},
        "c": {"verdict": "rejected", "verdict_class": None},
        "d": {"verdict": "unsure", "verdict_class": None},
    }
    dets = {
        "a": {"artifact_score": 0.40, "delta_t_c": 9.0, "model_version": _CANDIDATE_MV},
        "b": {"artifact_score": 0.05, "delta_t_c": 15.0, "model_version": _CANDIDATE_MV},
        "c": {"artifact_score": 0.01, "delta_t_c": 20.0, "model_version": _CANDIDATE_MV},
        "d": {"artifact_score": 0.02, "delta_t_c": 18.0, "model_version": _CANDIDATE_MV},
    }
    return adj, dets, {}


def test_only_CONFIRMED_findings_are_eligible():
    """The entire claim is that a human stood behind every line. A rejected or
    unsure verdict has not been stood behind — and note 'c' and 'd' carry the
    BEST scores, so a ranking that ignored the verdict would put them first."""
    adj, dets, anom = _fixtures()
    out = rank_confirmed(adj, dets, anom, top_n=10)
    assert [e.detection_id for e in out] == ["b", "a"]


def test_ordering_is_most_likely_real_first():
    adj, dets, anom = _fixtures()
    out = rank_confirmed(adj, dets, anom, top_n=10)
    assert out[0].detection_id == "b"      # score 0.05 beats 0.40
    assert [e.rank for e in out] == [1, 2]


def test_unscored_entries_sort_LAST_not_first():
    """`None` is 'never scored', not 'certainly real'."""
    adj = {"x": {"verdict": "confirmed"}, "y": {"verdict": "confirmed"}}
    dets = {"x": {"artifact_score": None, "model_version": _CANDIDATE_MV},
            "y": {"artifact_score": 0.9, "model_version": _CANDIDATE_MV}}
    out = rank_confirmed(adj, dets, {}, top_n=10)
    assert [e.detection_id for e in out] == ["y", "x"]


def test_top_n_truncates():
    adj, dets, anom = _fixtures()
    assert len(rank_confirmed(adj, dets, anom, top_n=1)) == 1


def test_an_adjudication_with_no_detection_is_skipped():
    out = rank_confirmed({"ghost": {"verdict": "confirmed"}}, {}, {}, top_n=10)
    assert out == []


def test_heavily_fabricated_crops_can_be_excluded():
    adj = {"x": {"verdict": "confirmed"}, "y": {"verdict": "confirmed"}}
    dets = {"x": {"artifact_score": 0.1, "crop_fabricated_fraction": 0.60,
                  "model_version": _CANDIDATE_MV},
            "y": {"artifact_score": 0.2, "crop_fabricated_fraction": 0.01,
                  "model_version": _CANDIDATE_MV}}
    out = rank_confirmed(adj, dets, {}, top_n=10, max_fabricated_fraction=0.05)
    assert [e.detection_id for e in out] == ["y"]


def test_UNMEASURED_fabrication_is_kept_not_dropped():
    """The field postdates most existing adjudications. Dropping every `None`
    would empty the list — absent is not 'known bad'."""
    adj = {"x": {"verdict": "confirmed"}}
    dets = {"x": {"artifact_score": 0.1, "crop_fabricated_fraction": None,
                  "model_version": _CANDIDATE_MV}}
    out = rank_confirmed(adj, dets, {}, top_n=10, max_fabricated_fraction=0.05)
    assert [e.detection_id for e in out] == ["x"]


# --------------------------------------------------------------------------- #
# the document's claims
# --------------------------------------------------------------------------- #

def _render(entries=None, **kw):
    opts = dict(site_name="Permian 087", flight_date="2026-08-25",
                not_looked_for=_NLF, reviewed_count=500)
    opts.update(kw)
    return render_screening_report(entries if entries is not None else [_entry()], **opts)


def test_the_report_states_it_is_not_complete():
    text = _render()
    assert "not a complete list" in text
    assert "What was not looked for" in text


def test_omitting_the_disclosure_is_refused():
    """Required argument AND non-empty: a ranked list of real defects reads as a
    complete list of defects unless it says otherwise."""
    with pytest.raises(ScreeningClaimError, match="not_looked_for"):
        _render(not_looked_for=[])
    with pytest.raises(TypeError):
        render_screening_report([_entry()], site_name="S", flight_date="d",
                                reviewed_count=1)          # no not_looked_for


def test_the_report_never_calls_the_findings_the_WORST():
    """'Worst' is a completeness claim wearing a superlative — they are the
    highest-RANKED entries in a list the detector was able to produce."""
    text = _render().lower()
    assert "worst" not in text
    assert "every defect" not in text


def test_the_report_carries_no_dollar_sign_and_no_site_total():
    import re

    text = _render([_entry(1), _entry(2)])
    assert "$" not in text
    assert "usd" not in text.lower()

    # ⚠️ Not a substring check on "total": the report SAYS "no total is stated
    # anywhere in this document", which is the sentence we want and contains the
    # word. What must be absent is a total-shaped CLAIM — a number presented as
    # the site's defect count.
    assert re.search(r"no\s+total is stated", text), "the disclaimer went missing"
    assert not re.search(r"total[^.\n]{0,30}[:=]\s*\d", text.lower())
    assert not re.search(r"\d+\s+(defects?|faults?)\s+(found|identified|detected)",
                         text.lower())


def test_an_empty_confirmed_set_says_so_rather_than_implying_a_clean_site():
    text = _render([])
    assert "No findings were confirmed in this review" in text
    assert "no defects" not in text.lower()


def test_write_produces_both_files_and_the_readme_says_it_IS_deliverable(tmp_path):
    out = write_screening_export(
        tmp_path, [_entry()], site_name="S", flight_date="2026-08-25",
        not_looked_for=_NLF, reviewed_count=100,
    )
    assert (out / "screening-report.md").is_file()
    readme = (out / "README.txt").read_text(encoding="utf-8")
    # The PARENT dir's README says "NOT FOR CUSTOMER DELIVERY" of its punch-list
    # exports. This one must not be mistaken for that.
    assert "this IS for the customer" in readme
    assert "does NOT claim" in readme


# --------------------------------------------------------------------------- #
# the model-STAGE gate
#
# 🔴 Until 2026-08-25 `rank_confirmed`'s only eligibility test was
# `verdict == "confirmed"`. A confirmed `-scaffold` candidate was therefore
# eligible for a customer document, held back only by `artifact_score=None`
# sorting unscored last — a sort order, not a gate.
#
# 🔑 A HUMAN VERDICT IS NOT A STAGE. The operator answers "is this thermal
# feature real?", which is not the same question as "was this produced by a
# component whose constants were chosen to ship?".
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("mv,ok", [
    (_CANDIDATE_MV, True),
    ("uniform_anomaly-0.1.0-prod+segment:module_segmenter-0.2.0-prod", True),
    ("hotspot_unet-0.4.0-shadow", True),
    (_SCAFFOLD_MV, False),
    ("submodule_geometry-0.1.0-scaffold", False),
    # 🔴 The scaffold is the UPSTREAM component here. A candidate head fed by a
    # scaffold segmenter is not deliverable — the segmenter chose which pixels
    # the head ever saw.
    ("hotspot_unet-0.4.0-candidate+segment:module_segmenter-0.2.0-scaffold", False),
    ("hotspot_unet-0.4.0-candidate+refine:pattern_classifier-0.1.0-scaffold", False),
])
def test_every_component_is_checked_not_just_the_first(mv, ok):
    assert is_deliverable_stage(mv) is ok


@pytest.mark.parametrize("mv", [None, "", "   ", "hotspot_unet-0.4.0",
                                "hotspot_unet-0.4.0-experimental", "garbage"])
def test_an_UNRECOGNISED_or_MISSING_stage_fails_CLOSED(mv):
    """🔴 The opposite default from `crop_fabricated_fraction`, on purpose.

    An unmeasured fabrication fraction is KEPT because the field postdates most
    adjudications and dropping every None would empty the list. A stage is not
    like that: `model_version` has been mandatory on every record since the
    initial commit, so absent means "I cannot tell what produced this" — and
    that must never read as "send it to the customer". An allow-list also means
    a stage nobody has thought of yet is refused rather than admitted."""
    assert is_deliverable_stage(mv) is False


def test_a_confirmed_SCAFFOLD_finding_is_not_eligible():
    """The gate itself, through the ranking path."""
    adj = {"good": {"verdict": "confirmed"}, "scaf": {"verdict": "confirmed"}}
    dets = {"good": {"artifact_score": 0.1, "model_version": _CANDIDATE_MV},
            "scaf": {"artifact_score": 0.01, "model_version": _SCAFFOLD_MV}}

    out = rank_confirmed(adj, dets, {}, top_n=10)

    # 🔑 Note "scaf" has the BETTER score, so a ranking that ignored the stage
    # would put it FIRST, not last.
    assert [e.detection_id for e in out] == ["good"]


def test_CANDIDATE_findings_still_ship____the_product_depends_on_it():
    """🔴 The anti-over-tightening test. `_is_publishable_model_version` requires
    every component to be `-prod`; using it here would empty the deliverable —
    measured, block 087's 5,834 findings are ALL `hotspot_unet-0.4.0-candidate`
    — and it would empty it SILENTLY, rendering as "No findings were confirmed
    in this review"."""
    from tnv.detect import _is_publishable_model_version

    assert _is_publishable_model_version(_CANDIDATE_MV) is False
    assert is_deliverable_stage(_CANDIDATE_MV) is True

    adj = {"x": {"verdict": "confirmed"}}
    dets = {"x": {"artifact_score": 0.1, "model_version": _CANDIDATE_MV}}
    assert len(rank_confirmed(adj, dets, {}, top_n=10)) == 1


def test_the_withholding_is_LOGGED_not_silent(caplog):
    """🔴 If the gate removed everything, the document would render "No findings
    were confirmed in this review" — which is FALSE. Findings were confirmed and
    then withheld, and those are different statements. The count stays out of the
    customer document (it is a count) and goes to the operator."""
    import logging

    adj = {"s1": {"verdict": "confirmed"}, "s2": {"verdict": "confirmed"}}
    dets = {"s1": {"model_version": _SCAFFOLD_MV},
            "s2": {"model_version": _SCAFFOLD_MV}}

    with caplog.at_level(logging.WARNING, logger="tnv.screening"):
        out = rank_confirmed(adj, dets, {}, top_n=10)

    assert out == []
    assert "withheld" in caplog.text
    assert "2" in caplog.text


def test_the_WRITE_path_refuses_independently(tmp_path):
    """🔴 The second layer. `rank_confirmed` filters, but a caller can build
    entries by hand and hand them straight to the writer — and a filter only one
    of two entry points applies is not a gate. This one RAISES, matching
    `assert_no_money_or_count`."""
    with pytest.raises(ScreeningClaimError, match="scaffold"):
        write_screening_export(
            tmp_path, [_entry(model_version=_SCAFFOLD_MV)],
            site_name="S", flight_date="2026-08-25",
            not_looked_for=_NLF, reviewed_count=10,
        )
    assert not (tmp_path / "deliverable_unpublishable").exists()


def test_the_write_gate_runs_BEFORE_anything_is_written(tmp_path):
    """A file that exists is a file that can be sent — same rule as the money
    gate, and the stage check must sit on the same side of the write."""
    with pytest.raises(ScreeningClaimError):
        write_screening_export(
            tmp_path, [_entry(1), _entry(2, model_version=None)],
            site_name="S", flight_date="2026-08-25",
            not_looked_for=_NLF, reviewed_count=10,
        )
    assert not (tmp_path / "deliverable_unpublishable").exists()


def test_model_version_is_REQUIRED_on_an_entry():
    """No default: a row that cannot say what produced it is exactly the row
    that must not be exported, and a default lets a caller build one by
    forgetting."""
    with pytest.raises(TypeError):
        ScreeningEntry(
            rank=1, detection_id="d1", verdict_class=None, delta_t_c=1.0,
            lat=None, lon=None, address=None, recommended_action=None,
            thermal_thumbnail=None,
        )


def test_the_allow_list_is_not_empty():
    """Anti-vacuity: an empty DELIVERABLE_STAGES would make every entry fail the
    gate and every test above pass for the wrong reason."""
    assert DELIVERABLE_STAGES
    assert "candidate" in DELIVERABLE_STAGES
    assert "scaffold" not in DELIVERABLE_STAGES

