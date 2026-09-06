"""Tests for the substation screening deliverable.

The gates are the product here. A screening document's whole claim is that a
human stood behind every line and that it never claims completeness — plus, for
substation only, that nothing restricted leaves the building.
"""
from __future__ import annotations

import json

import pytest

from tnv.screening import ScreeningClaimError
from tnv.substation_review import SubstationReviewItem
from tnv.substation_screening import (
    DELIVERABLE_CIP_CLASSIFICATION,
    SubstationScreeningEntry,
    assert_cip_public,
    rank_confirmed,
    render_report,
    write_substation_screening_export,
)

NOT_LOOKED_FOR = ["Partial discharge / corona", "Vegetation encroachment"]


def entry(cip="public", key="Bay 4|breaker|32.119900|-102.534600", **kw):
    base = dict(asset_key=key, bay_name="Bay 4", component_class="breaker",
                peak_temp_c=82.9, delta_t_ambient_c=57.9, severity_tier="critical",
                lat=32.1199, lon=-102.5346, nerc_cip_classification=cip)
    base.update(kw)
    return SubstationScreeningEntry(**base)


def item(key="k1", cip="public", **kw):
    base = dict(asset_key=key, bay_name="Bay 4", component_class="breaker",
                peak_temp_c=82.9, delta_t_ambient_c=57.9,
                severity_tier="critical", lat=32.1199, lon=-102.5346,
                nerc_cip_classification=cip)
    base.update(kw)
    return SubstationReviewItem(**base)


# --------------------------------------------------------------------------
# The NERC CIP gate -- the one substation must never bypass
# --------------------------------------------------------------------------

@pytest.mark.parametrize("cip", ["BCSI", "CEII", "unknown", "", None,
                                 "Public", "PUBLIC", "public "])
def test_anything_that_is_not_exactly_public_is_REFUSED(cip):
    """An allowlist, not a denylist.

    A gate written as "not BCSI" would silently pass every classification
    nobody has thought of yet, and case/whitespace variants besides.
    """
    with pytest.raises(ScreeningClaimError, match="CIP-011-3|not 'public'|public"):
        assert_cip_public([entry(cip=cip)])


def test_public_passes():
    assert_cip_public([entry(cip="public")])   # does not raise


def test_ONE_restricted_entry_refuses_the_WHOLE_document():
    """Filtering would yield a shorter document that still looks complete.

    The operator would have no way to see records were withheld, and a
    substation deliverable silently missing its restricted findings is worse
    than one that refuses to build.
    """
    with pytest.raises(ScreeningClaimError):
        assert_cip_public([entry(), entry(key="k2", cip="BCSI"), entry(key="k3")])


def test_the_cip_gate_runs_at_the_WRITE_boundary_too(tmp_path):
    """Entries can be hand-built and passed straight to the writer."""
    with pytest.raises(ScreeningClaimError):
        write_substation_screening_export(
            tmp_path, [entry(cip="BCSI")], site_name="S", flight_date="2026-09-06",
            not_looked_for=NOT_LOOKED_FOR, examined=10)


def test_the_constant_is_the_string_the_gate_checks():
    assert DELIVERABLE_CIP_CLASSIFICATION == "public"


# --------------------------------------------------------------------------
# Only human-confirmed findings
# --------------------------------------------------------------------------

def test_only_confirmed_verdicts_are_eligible():
    items = [item(key="a"), item(key="b"), item(key="c")]
    adj = {"a": {"verdict": "confirmed"},
           "b": {"verdict": "rejected"},
           "c": {"verdict": "unsure"}}
    out = rank_confirmed(items, adj)
    assert [e.asset_key for e in out] == ["a"]


def test_an_UNADJUDICATED_item_is_not_eligible():
    """Nobody has verified it; the document's whole claim is that they have."""
    assert rank_confirmed([item(key="a")], {}) == []


def test_the_join_is_on_asset_key_not_detection_id():
    """asset_key survives a re-run; detection_id is a fresh uuid4."""
    it = item(key="stable-key")
    it.detection_id = "uuid-that-will-change"
    assert len(rank_confirmed([it], {"stable-key": {"verdict": "confirmed"}})) == 1
    assert rank_confirmed([it], {"uuid-that-will-change":
                                 {"verdict": "confirmed"}}) == []


def test_a_malformed_verdict_entry_is_not_treated_as_confirmed():
    assert rank_confirmed([item(key="a")], {"a": "confirmed"}) == []


def test_the_cip_classification_is_carried_through_to_the_entry():
    out = rank_confirmed([item(key="a", cip="BCSI")],
                         {"a": {"verdict": "confirmed"}})
    assert out[0].nerc_cip_classification == "BCSI"   # so the gate can refuse it


# --------------------------------------------------------------------------
# What the document must never claim
# --------------------------------------------------------------------------

def test_a_dollar_figure_on_a_row_is_REFUSED(tmp_path):
    e = entry()
    e.annual_revenue_loss_usd = 12000.0      # smuggled in by a caller
    with pytest.raises(ScreeningClaimError):
        write_substation_screening_export(
            tmp_path, [e], site_name="S", flight_date="2026-09-06",
            not_looked_for=NOT_LOOKED_FOR, examined=10)


def test_a_zeroed_dollar_figure_is_still_a_claim(tmp_path):
    """0.0 is a loss claim; the gate checks presence, not truthiness."""
    e = entry()
    e.annual_revenue_loss_usd = 0.0
    with pytest.raises(ScreeningClaimError):
        write_substation_screening_export(
            tmp_path, [e], site_name="S", flight_date="2026-09-06",
            not_looked_for=NOT_LOOKED_FOR, examined=10)


def test_an_empty_not_looked_for_is_REFUSED():
    """Without the disclosure a reader infers the list is everything."""
    with pytest.raises(ScreeningClaimError, match="not_looked_for"):
        render_report([entry()], site_name="S", flight_date="d",
                      not_looked_for=[], examined=10)


def test_the_report_states_no_total_and_no_money():
    body = render_report([entry()], site_name="S", flight_date="2026-09-06",
                         not_looked_for=NOT_LOOKED_FOR, examined=42)
    assert "not a complete list" in body
    assert "no total is stated" in body
    assert "$" not in body


def test_the_report_never_calls_the_findings_the_WORST():
    """'Worst' is a completeness claim wearing a superlative."""
    body = render_report([entry()], site_name="S", flight_date="d",
                         not_looked_for=NOT_LOOKED_FOR, examined=10)
    assert "worst" not in body.lower()


# --------------------------------------------------------------------------
# Absent readings
# --------------------------------------------------------------------------

def test_an_unmeasured_rise_prints_NOT_MEASURED_not_zero():
    """Solar shipped '0 m/s -- PASS' for a wind reading IEC requires.

    Printing 0.0 K for an unmeasured rise is the same bug: the failure path
    producing the value that means 'fine'.
    """
    body = render_report([entry(delta_t_phase_c=None, delta_t_ambient_c=None)],
                         site_name="S", flight_date="d",
                         not_looked_for=NOT_LOOKED_FOR, examined=10)
    assert "not measured" in body
    assert "0.0 K" not in body


def test_a_measured_rise_is_printed_with_its_value():
    body = render_report([entry(delta_t_ambient_c=57.9)], site_name="S",
                         flight_date="d", not_looked_for=NOT_LOOKED_FOR,
                         examined=10)
    assert "57.9 K" in body


def test_an_empty_report_is_NOT_a_clean_bill():
    body = render_report([], site_name="S", flight_date="d",
                         not_looked_for=NOT_LOOKED_FOR, examined=10)
    assert "does not state that the equipment is healthy" in body


# --------------------------------------------------------------------------
# On disk
# --------------------------------------------------------------------------

def test_the_export_writes_report_and_entries(tmp_path):
    out = write_substation_screening_export(
        tmp_path, [entry()], site_name="Example Substation",
        flight_date="2026-09-06", not_looked_for=NOT_LOOKED_FOR, examined=42)
    assert out.is_file()
    body = out.read_text(encoding="utf-8")
    assert "Example Substation" in body
    assert "from 42" in body
    rows = json.loads((out.parent / "entries.json").read_text(encoding="utf-8"))
    assert rows["entries"][0]["asset_key"] == entry().asset_key


def test_the_export_lands_under_deliverable_unpublishable(tmp_path):
    """It is a narrower artefact, not a promotion of the census export."""
    out = write_substation_screening_export(
        tmp_path, [entry()], site_name="S", flight_date="d",
        not_looked_for=NOT_LOOKED_FOR, examined=1)
    rel = out.relative_to(tmp_path).as_posix()
    assert rel.startswith("deliverable_unpublishable/substation_screening/")
