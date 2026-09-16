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
            not_looked_for=_NLF, present_but_not_screened=(), reviewed_count=10,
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
    """⚠️ REWRITTEN 2026-09-10: this now REFUSES rather than returning [].

    The skip itself is unchanged — an unmatched adjudication is still passed
    over rather than crashing on a missing key. What changed is the outcome at
    the function level: when every confirmed verdict fails to ATTACH, building
    the document anyway produces a plausible-looking export missing all of its
    content. `apply_verdicts` has had an `orphaned` check for exactly this;
    `rank_confirmed` had none.

    Here 1 of 1 confirmed verdicts is unattachable, which is the wholesale
    case the refusal exists for — the shape a re-flight produces at scale.
    """
    with pytest.raises(ScreeningClaimError, match="could not be attached"):
        rank_confirmed({"ghost": {"verdict": "confirmed"}}, {}, {}, top_n=10)


def test_an_unmatched_adjudication_is_still_skipped_not_crashed_on():
    """⛔ THE HALF THAT DID NOT CHANGE. The skip must still be a skip: one
    ghost among findings that DO join is passed over, and the export is built
    from the rest."""
    adj = {"ghost": {"verdict": "confirmed"},
           "x": {"verdict": "confirmed"}, "y": {"verdict": "confirmed"}}
    dets = {"x": {"artifact_score": 0.1, "model_version": _CANDIDATE_MV},
            "y": {"artifact_score": 0.2, "model_version": _CANDIDATE_MV}}
    out = rank_confirmed(adj, dets, {}, top_n=10)
    assert [e.detection_id for e in out] == ["x", "y"]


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
                not_looked_for=_NLF, present_but_not_screened=(), reviewed_count=500)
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

    # ⚠️ Not a substring check on "total". Since 2026-09-16 the PDF prints
    # census counts (owner decision), so the markdown no longer says "no
    # total is stated"; it says any total is a qualified count of detector
    # output, not a defect census. What must still be absent HERE is a
    # total-shaped CLAIM — a number presented as the site's defect count.
    assert re.search(r"not a defect census", text), "the disclaimer went missing"
    assert re.search(r"recall is not measured", text)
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
        not_looked_for=_NLF, present_but_not_screened=(), reviewed_count=100,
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
            not_looked_for=_NLF, present_but_not_screened=(), reviewed_count=10,
        )
    assert not (tmp_path / "deliverable_unpublishable").exists()


def test_the_write_gate_runs_BEFORE_anything_is_written(tmp_path):
    """A file that exists is a file that can be sent — same rule as the money
    gate, and the stage check must sit on the same side of the write."""
    with pytest.raises(ScreeningClaimError):
        write_screening_export(
            tmp_path, [_entry(1), _entry(2, model_version=None)],
            site_name="S", flight_date="2026-08-25",
            not_looked_for=_NLF, present_but_not_screened=(), reviewed_count=10,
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



# --------------------------------------------------------------------------- #
# the module_id join (2026-08-30)
#
# `detection_id` is a uuid4 minted per detect run. Measured on a 60-frame re-run
# of block 087: 0 of 102 survived, 101 of 101 `module_id`s did. Every one-click
# flow re-runs detect before analyse, so without this fallback the export
# rendered "No findings were confirmed" — false, in the direction of a clean
# site.
# --------------------------------------------------------------------------- #

_GV_OLD = "cropgrid-1.1.0+dims:1002x2008+gsd:0.894+gap:0.0"
_GV_NEW = "cropgrid-1.2.0+dims:1002x2008+gsd:0.894+gap:0.0"
_GV_REKEY = "cropgrid-1.2.0+dims:1130x2280+gsd:1.0+gap:0.0"


def _reran(det_extra=None, adj_extra=None):
    """One confirmed verdict whose detection_id is GONE — only module_id is left."""
    adj = {"old-uuid": dict({"verdict": "confirmed",
                             "verdict_class": "single_cell_hotspot",
                             "module_id": "F1:r3m7"}, **(adj_extra or {}))}
    dets = {"new-uuid": dict({"module_id": "F1:r3m7", "artifact_score": 0.1,
                              "delta_t_c": 11.0, "model_version": _CANDIDATE_MV},
                             **(det_extra or {}))}
    return adj, dets


def test_a_verdict_survives_a_detect_rerun_via_module_id():
    adj, dets = _reran()
    out = rank_confirmed(adj, dets, {}, top_n=10)
    assert [e.detection_id for e in out] == ["old-uuid"]
    assert out[0].delta_t_c == 11.0        # it really joined the NEW detection


def test_a_REKEYED_grid_is_refused_not_joined():
    """`module_id` is `r{row}m{index_in_row}` — a POSITION. Across a re-key the
    same string names different glass, and a mis-joined verdict is a wrong
    finding in the one document claiming a human stood behind every line."""
    adj, dets = _reran(det_extra={"crop_grid_version": _GV_REKEY},
                       adj_extra={"crop_grid_version": _GV_OLD})
    assert rank_confirmed(adj, dets, {}, top_n=10) == []


def test_a_declared_content_only_transition_carries_ONLY_when_stamped():
    """Eligibility is not permission: the adjudication must also carry
    `content_invariant_through` naming the target."""
    unstamped, dets = _reran(det_extra={"crop_grid_version": _GV_NEW},
                             adj_extra={"crop_grid_version": _GV_OLD})
    assert rank_confirmed(unstamped, dets, {}, top_n=10) == []

    stamped, dets = _reran(det_extra={"crop_grid_version": _GV_NEW},
                           adj_extra={"crop_grid_version": _GV_OLD,
                                      "content_invariant_through": "1.2.0"})
    assert len(rank_confirmed(stamped, dets, {}, top_n=10)) == 1


def test_an_AMBIGUOUS_module_id_is_never_used_as_a_key():
    """Two observations of one module: attaching the verdict to either is a
    coin flip, and a silently wrong finding is worse than a missing one.

    ⚠️ The fixture carries a SECOND verdict that joins cleanly, added
    2026-09-10. Without it the ambiguous verdict is 1 of 1 unattachable, which
    trips the wholesale-failure refusal and the test would pass for the wrong
    reason — proving the export refuses, not that ambiguity is never keyed on.
    """
    adj, dets = _reran()
    dets["another-uuid"] = {"module_id": "F1:r3m7", "artifact_score": 0.2,
                            "model_version": _CANDIDATE_MV}
    adj["clean"] = {"verdict": "confirmed", "module_id": "F9:r0m0"}
    dets["clean"] = {"module_id": "F9:r0m0", "artifact_score": 0.3,
                     "model_version": _CANDIDATE_MV}

    out = rank_confirmed(adj, dets, {}, top_n=10)
    assert [e.detection_id for e in out] == ["clean"], (
        "the ambiguous module_id was used as a join key")


def test_the_module_id_fallback_does_not_fire_when_the_detection_id_still_hits():
    """The direct key wins, so a bare re-analyse is unaffected."""
    adj = {"same-id": {"verdict": "confirmed", "module_id": "F1:r3m7"}}
    dets = {"same-id": {"module_id": "F1:r3m7", "delta_t_c": 1.0,
                        "artifact_score": 0.1, "model_version": _CANDIDATE_MV},
            "other": {"module_id": "F1:r3m7", "delta_t_c": 99.0,
                      "artifact_score": 0.0, "model_version": _CANDIDATE_MV}}
    out = rank_confirmed(adj, dets, {}, top_n=10)
    assert out[0].delta_t_c == 1.0


def test_the_stage_gate_still_applies_to_a_module_id_join():
    """A fallback must not become a way around a gate the direct path enforces."""
    adj, dets = _reran(det_extra={"model_version": _SCAFFOLD_MV})
    assert rank_confirmed(adj, dets, {}, top_n=10) == []


# --------------------------------------------------------------------------- #
# present-but-not-screened (2026-08-30)
# --------------------------------------------------------------------------- #

def test_a_class_the_detector_cannot_produce_is_disclosed_as_not_screened():
    """42 block-087 entries carry `bypass_diode` as an OPERATOR relabel, and the
    detector emits it never. Dropping the caveat let 42 findings read as
    coverage."""
    from tnv.screening import _classes_present_but_not_screened
    anomalies = {"1": {"class_slug": "single_cell_hotspot"}}
    entries = [_entry(1, verdict_class="bypass_diode"),
               _entry(2, verdict_class="single_cell_hotspot")]
    out = _classes_present_but_not_screened(
        {"bypass_diode": {"label": "Bypass-diode failure"}}, anomalies, entries)
    assert out == ["Bypass-diode failure"]


def test_the_report_says_a_present_class_is_NOT_evidence_of_coverage():
    body = _render(present_but_not_screened=["Bypass-diode failure"])
    assert "Present in this list, but not systematically screened for" in body
    assert "Bypass-diode failure" in body
    assert "not** evidence that the site was screened" in body


def test_the_section_is_absent_when_every_class_has_a_producer():
    """It must not print an empty scare-heading on a run with nothing to warn."""
    assert "not systematically screened for" not in _render(
        present_but_not_screened=[])


# --------------------------------------------------------------------------- #
# the deliverable a customer actually receives (2026-08-31)
# --------------------------------------------------------------------------- #

def test_a_bare_module_id_is_NOT_printed_as_an_address():
    """🔴 5,834 of 5,837 block-087 findings printed
    `Address: 392171f24c88:r1m13` -- a frame content-hash and a grid index. A
    crew cannot navigate to it, and the label is a claim the value cannot
    support."""
    from tnv.screening import plant_address
    e = _entry(1, address="392171f24c88:r1m13", module_id="392171f24c88:r1m13")
    assert plant_address(e) is None


def test_a_REAL_plant_address_survives():
    """The guard must remove the grid key without removing a genuine address."""
    from tnv.screening import plant_address
    e = _entry(1, address="INV-03 / STR-12 / M7", module_id="392171f24c88:r1m13")
    assert plant_address(e) == "INV-03 / STR-12 / M7"


@pytest.mark.parametrize("addr", [None, "", "   ", "(unaddressed)"])
def test_an_absent_address_is_None(addr):
    from tnv.screening import plant_address
    assert plant_address(_entry(1, address=addr, module_id="f:r1m1")) is None


def test_the_report_omits_the_address_line_when_there_is_no_topology():
    body = _render([_entry(1, address="f00d:r1m13", module_id="f00d:r1m13")])
    assert "Address" not in body
    assert "f00d:r1m13" not in body          # the key must not leak at all


def test_the_report_shows_a_real_address_when_there_is_one():
    body = _render([_entry(1, address="INV-03 / STR-12", module_id="f00d:r1m13")])
    assert "Plant address: INV-03 / STR-12" in body


def test_both_crops_are_embedded_and_referenced_RELATIVELY():
    """A folder a customer receives must be self-contained -- an `../../analysis`
    path renders as a broken image the moment it is emailed."""
    body = _render([_entry(1, thermal_thumbnail="thumbnails/abc_thermal.png",
                           rgb_thumbnail="thumbnails/abc_rgb.png")])
    assert "![thermal crop, finding 1](images/abc_thermal.png)" in body
    assert "![visible crop, finding 1](images/abc_rgb.png)" in body
    assert "../" not in body


def test_a_finding_with_no_crop_SAYS_SO():
    """Absence must be stated. A silently image-less finding reads as an
    oversight rather than as a finding the reader cannot check."""
    body = _render([_entry(1, thermal_thumbnail=None, rgb_thumbnail=None)])
    assert "No crop image was produced" in body


def test_write_copies_the_crops_into_the_export(tmp_path):
    src = tmp_path / "analysis" / "thumbnails"
    src.mkdir(parents=True)
    (src / "abc_thermal.png").write_bytes(b"\x89PNG_t")
    (src / "abc_rgb.png").write_bytes(b"\x89PNG_r")
    out = write_screening_export(
        tmp_path,
        [_entry(1, thermal_thumbnail="thumbnails/abc_thermal.png",
                rgb_thumbnail="thumbnails/abc_rgb.png")],
        site_name="S", flight_date="2026-08-11",
        not_looked_for=_NLF, present_but_not_screened=(), reviewed_count=10)
    assert (out / "images" / "abc_thermal.png").read_bytes() == b"\x89PNG_t"
    assert (out / "images" / "abc_rgb.png").read_bytes() == b"\x89PNG_r"


def test_a_crop_that_cannot_be_copied_is_WARNED_not_swallowed(tmp_path, caplog):
    import logging
    (tmp_path / "analysis").mkdir(parents=True)
    with caplog.at_level(logging.WARNING, logger="tnv.screening"):
        write_screening_export(
            tmp_path, [_entry(1, thermal_thumbnail="thumbnails/gone.png")],
            site_name="S", flight_date="2026-08-11",
            not_looked_for=_NLF, present_but_not_screened=(), reviewed_count=10)
    assert "could not be found" in caplog.text


def test_the_LOCATION_survives_a_re_detect(monkeypatch):
    """🔴🔴 THE CUSTOMER-FACING ONE. `anomalies` was joined on the
    ADJUDICATION KEY — the `detection_id` frozen when a human judged — while it
    is keyed by the CURRENT id. `detection_id` is uuid4 and survives 0 of 102
    re-runs, so after any re-detect the lookup matched nothing.

    Measured 2026-09-04 on block 087: **0 of 488** confirmed keys were present,
    so every entry got `{}` and the delivered report rendered
    "Location: not located" on 100% of findings, dropped the plant address, and
    fell back to "Suggested action: inspect" in place of the class's real
    recommended_action. The thumbnails come off `det`, so the document rendered
    complete and confident with the geometry silently stripped.

    The fixture reproduces exactly that: the verdict is keyed `old-key`, the
    detection carries a NEW `detection_id`, and `anomalies` is keyed by the new
    one — which is the state of every site after a re-run.
    """
    adj = {"old-key": {"verdict": "confirmed",
                       "verdict_class": "single_cell_hotspot",
                       "module_id": "f:r1m1"}}
    dets = {"old-key": {"detection_id": "new-id", "module_id": "f:r1m1",
                        "artifact_score": 0.05, "delta_t_c": 15.0,
                        "model_version": _CANDIDATE_MV}}
    anom = {"new-id": {"lat": 32.1, "lon": -102.0, "address": "12A072 / LBD06",
                       "recommended_action": "Dispatch: replace module"}}

    out = rank_confirmed(adj, dets, anom, top_n=10)
    assert len(out) == 1
    e = out[0]
    assert e.lat == 32.1 and e.lon == -102.0, (
        "the location was dropped — this renders as 'Location: not located' "
        "to a paying customer")
    assert e.address == "12A072 / LBD06"


def test_a_finding_with_NO_resolved_detection_id_still_joins_by_its_own_key():
    """The fallback must stay. A detection record predating the
    `detection_id` field, or a supplement row, has none — and joining on
    `None` would drop a location that IS reachable by the verdict key."""
    adj = {"k": {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"}}
    dets = {"k": {"artifact_score": 0.05, "delta_t_c": 15.0,
                  "model_version": _CANDIDATE_MV}}
    anom = {"k": {"lat": 1.0, "lon": 2.0}}
    out = rank_confirmed(adj, dets, anom, top_n=10)
    assert out[0].lat == 1.0


# ---------------------------------------------------------------------------
# The as-built circuit — what turns a coordinate into a work order
# ---------------------------------------------------------------------------

def _zone():
    from tnv.lbd_zones import LbdZone

    return LbdZone(
        name="12A072_LBD01", strings=21, modules=588, trackers=7, landing=13,
        trench="12A072T1", lat_c=32.11425, lon_c=-102.55639,
        lat_south=32.11380, lat_north=32.11470,
        lon_west=-102.55657, lon_east=-102.55622,
    )


def _addr_entry(**over):
    from tnv.screening import ScreeningEntry

    kw = dict(rank=1, detection_id="d1", model_version="uniform_anomaly-0.1.0-prod",
              verdict_class="multi_cell_hotspot", delta_t_c=12.9,
              lat=32.11425, lon=-102.55639, address=None,
              recommended_action="Replace module", thermal_thumbnail=None)
    kw.update(over)
    return ScreeningEntry(**kw)


def test_a_finding_inside_a_known_circuit_gets_a_NAVIGABLE_address():
    """🔴 THE FIELD THAT MAKES THE DOCUMENT ACTIONABLE.

    `asset_address()` was fully built and tested — and nothing in the pipeline
    called it. The customer report printed a bare lat/lon, which on these
    flights is metre-grade (no RTK) against a 4.77 m tracker pitch: it locates
    an area, not a module. The market-leader deliverable this was benchmarked
    against carries no GPS at all, because a crew navigates by asset address.
    """
    from tnv.screening import _asset_address_for

    got = _asset_address_for(32.11425, -102.55639, [_zone()])
    assert got is not None
    assert "12A072" in got and "LBD01" in got
    assert "588 modules" in got and "trench 12A072T1" in got


def test_the_circuit_is_printed_ABOVE_the_coordinate():
    """The ordering is the point: the circuit is what a crew acts on, the
    coordinate is what a pilot re-flies to."""
    from tnv.screening import render_screening_report

    md = render_screening_report(
        [_addr_entry(asset_address="12A072 / LBD01 - 21 strings, 588 modules, "
                              "landing 13, trench 12A072T1")],
        site_name="S", flight_date="2026-07-31",
        # ⚠️ Non-empty on purpose: the renderer REFUSES an empty
        # `not_looked_for`, because a list of real findings with no stated
        # scope reads as a complete list of findings. That guard is the point
        # of the document and the fixture must not route around it.
        not_looked_for=["Soiling"],
        present_but_not_screened=[], reviewed_count=1)
    assert "* Circuit: 12A072 / LBD01" in md
    assert md.index("* Circuit:") < md.index("* Location:"), (
        "the navigable field must come first")


def test_a_site_with_NO_asbuilt_topology_prints_no_circuit_line_at_all():
    """⛔ None means the platform has no address, and the renderer must print
    NOTHING. Most sites have no DC schedule; 'unknown circuit' would invent a
    circuit a crew could be sent to."""
    from tnv.screening import _asset_address_for, render_screening_report

    assert _asset_address_for(32.11425, -102.55639, []) is None
    assert _asset_address_for(32.11425, -102.55639, None) is None
    md = render_screening_report(
        [_addr_entry(asset_address=None)], site_name="S", flight_date="d",
        not_looked_for=["Soiling"], present_but_not_screened=[],
        reviewed_count=1)
    assert "Circuit" not in md
    assert "* Location:" in md, "the coordinate must survive as the fallback"


def test_a_finding_OUTSIDE_every_known_circuit_gets_none():
    """A coordinate that lands in no zone is not 'the nearest circuit'. The
    same reasoning as an absent schedule: guessing sends a crew to the wrong
    box with a confident number."""
    from tnv.screening import _asset_address_for

    assert _asset_address_for(33.0, -103.0, [_zone()]) is None


def test_a_finding_with_NO_COORDINATE_gets_none_QUIETLY(caplog):
    """⚠️ None CLEANLY, not None via a logged traceback.

    Mutation testing caught this: deleting the early return still returned
    None, because `float(None)` raises and the exception handler swallows it.
    Same answer, very different behaviour — the handler logs a full traceback,
    and on a site with ~9,900 detections a finding without a coordinate would
    flood the operator's log with stack traces for a condition that is
    ordinary. The guard exists to keep an expected absence quiet.
    """
    import logging

    from tnv.screening import _asset_address_for

    with caplog.at_level(logging.ERROR):
        assert _asset_address_for(None, None, [_zone()]) is None
        assert _asset_address_for(32.11425, None, [_zone()]) is None
        assert _asset_address_for(32.11425, -102.55639, []) is None
    assert not caplog.records, (
        "an absent coordinate or an absent schedule is an ORDINARY state and "
        "must not be logged as an error: %r" % [r.message for r in caplog.records])


def test_a_MALFORMED_zone_file_costs_the_address_not_the_deliverable():
    """⚠️ The screening export is the one artifact that reaches a paying
    customer. A bad zone file must degrade the finding to 'no circuit', never
    take down the document."""
    from tnv.screening import _asset_address_for

    class _Exploding:
        def __len__(self):
            return 1
        def __iter__(self):
            raise RuntimeError("corrupt zone file")

    assert _asset_address_for(32.11425, -102.55639, _Exploding()) is None


def test_the_export_folder_holds_ONLY_this_reports_imagery(tmp_path):
    """🔴 A CUSTOMER-FACING FOLDER THAT ACCUMULATED SUPERSEDED FINDINGS.

    The crop copy is additive, so re-exporting after a re-detect left every
    previous run's images behind. Measured on block 087 on 2026-09-06: 596 PNGs
    in a folder whose report referenced 296. Half the imagery a customer would
    receive belonged to a superseded export — pictures of findings the document
    does not stand behind, arriving alongside findings it does, with nothing to
    tell them apart.
    """
    from tnv.screening import IMAGE_SUBDIR, SCREENING_SUBDIR, write_screening_export

    site = tmp_path / "site"
    (site / "analysis" / "thumbnails").mkdir(parents=True)
    for name in ("a_thermal.png", "a_rgb.png"):
        (site / "analysis" / "thumbnails" / name).write_bytes(b"\x89PNG\r\n")

    img_dir = site / "deliverable_unpublishable" / SCREENING_SUBDIR / IMAGE_SUBDIR
    img_dir.mkdir(parents=True)
    orphan = img_dir / "from_a_previous_export_rgb.png"
    orphan.write_bytes(b"\x89PNG\r\n")

    entry = ScreeningEntry(
        rank=1, detection_id="d1", model_version="uniform_anomaly-0.1.0-prod",
        verdict_class="multi_cell_hotspot", delta_t_c=12.0, lat=1.0, lon=2.0,
        address=None, recommended_action="Replace",
        thermal_thumbnail="thumbnails/a_thermal.png",
        rgb_thumbnail="thumbnails/a_rgb.png")

    write_screening_export(
        site, [entry], site_name="S", flight_date="2026-07-31",
        not_looked_for=["Soiling"], present_but_not_screened=[],
        reviewed_count=1)

    names = sorted(p.name for p in img_dir.iterdir() if p.is_file())
    assert names == ["a_rgb.png", "a_thermal.png"]
    assert not orphan.exists(), (
        "a superseded crop survived into the folder a customer receives")


def test_the_sweep_never_touches_anything_outside_the_image_dir(tmp_path):
    """⛔ Scoped, so this can never become a general delete. It removes only
    files DIRECTLY IN the export's own image subdirectory — not the report
    beside it, and never recursively."""
    from tnv.screening import IMAGE_SUBDIR, SCREENING_SUBDIR, write_screening_export

    site = tmp_path / "site"
    (site / "analysis" / "thumbnails").mkdir(parents=True)
    (site / "analysis" / "thumbnails" / "a_rgb.png").write_bytes(b"\x89PNG\r\n")

    root = site / "deliverable_unpublishable" / SCREENING_SUBDIR
    (root / IMAGE_SUBDIR).mkdir(parents=True)
    sibling = root / "operator-notes.txt"
    sibling.write_text("keep me", encoding="utf-8")
    nested = root / IMAGE_SUBDIR / "sub"
    nested.mkdir()
    (nested / "deep.png").write_bytes(b"\x89PNG\r\n")

    entry = ScreeningEntry(
        rank=1, detection_id="d1", model_version="uniform_anomaly-0.1.0-prod",
        verdict_class="multi_cell_hotspot", delta_t_c=12.0, lat=1.0, lon=2.0,
        address=None, recommended_action="Replace", thermal_thumbnail=None,
        rgb_thumbnail="thumbnails/a_rgb.png")
    write_screening_export(
        site, [entry], site_name="S", flight_date="d",
        not_looked_for=["Soiling"], present_but_not_screened=[],
        reviewed_count=1)

    assert sibling.read_text(encoding="utf-8") == "keep me"
    assert (nested / "deep.png").exists(), "the sweep recursed"
