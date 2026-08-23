"""Tests for tnv.screening — the triage deliverable.

The whole value of this product is what it REFUSES to say, so most of these test
absences: no count, no dollar figure, no implied completeness, no superlative.
"""

from __future__ import annotations

import pytest

from tnv.screening import (
    FORBIDDEN_FIELDS,
    ScreeningClaimError,
    ScreeningEntry,
    assert_no_money_or_count,
    rank_confirmed,
    render_screening_report,
    write_screening_export,
)

_NLF = ["cracked glass — no detector exists for this class",
        "junction-box faults — never produced by any flight"]


def _entry(rank=1, **kw):
    base = dict(
        rank=rank, detection_id=f"d{rank}", verdict_class="single_cell_hotspot",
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
        "a": {"artifact_score": 0.40, "delta_t_c": 9.0},
        "b": {"artifact_score": 0.05, "delta_t_c": 15.0},
        "c": {"artifact_score": 0.01, "delta_t_c": 20.0},
        "d": {"artifact_score": 0.02, "delta_t_c": 18.0},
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
    dets = {"x": {"artifact_score": None}, "y": {"artifact_score": 0.9}}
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
    dets = {"x": {"artifact_score": 0.1, "crop_fabricated_fraction": 0.60},
            "y": {"artifact_score": 0.2, "crop_fabricated_fraction": 0.01}}
    out = rank_confirmed(adj, dets, {}, top_n=10, max_fabricated_fraction=0.05)
    assert [e.detection_id for e in out] == ["y"]


def test_UNMEASURED_fabrication_is_kept_not_dropped():
    """The field postdates most existing adjudications. Dropping every `None`
    would empty the list — absent is not 'known bad'."""
    adj = {"x": {"verdict": "confirmed"}}
    dets = {"x": {"artifact_score": 0.1, "crop_fabricated_fraction": None}}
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
