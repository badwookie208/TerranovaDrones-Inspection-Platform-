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
    # ⛔ This used to assert `asset_key` was written, which is what LOCKED THE
    # LEAK IN: the key concatenates the bay designation with a ~0.11 m
    # coordinate, so the test was pinning BES topology into the customer file.
    # A test can enforce a defect as firmly as it enforces a requirement.
    assert "asset_key" not in rows["entries"][0]
    assert rows["entries"][0]["component_class"] == "breaker"


def test_the_export_lands_under_deliverable_unpublishable(tmp_path):
    """It is a narrower artefact, not a promotion of the census export."""
    out = write_substation_screening_export(
        tmp_path, [entry()], site_name="S", flight_date="d",
        not_looked_for=NOT_LOOKED_FOR, examined=1)
    rel = out.relative_to(tmp_path).as_posix()
    assert rel.startswith("deliverable_unpublishable/substation_screening/")


# --------------------------------------------------------------------------
# The CLI -- because a module an operator cannot invoke is not delivered
# --------------------------------------------------------------------------

def _seed(site, verdicts=True):
    (site / "analysis").mkdir(parents=True, exist_ok=True)
    d = {
        "detection_id": "u1", "bay_id": "Bay 4", "bay_name": "Bay 4",
        "component_class": "breaker", "component_material": "painted_steel",
        "centroid_lat": 32.1199, "centroid_lon": -102.5346,
        "peak_temp_c": 82.9, "delta_t_phase_c": 57.9, "delta_t_ambient_c": 57.9,
        "severity_tier": "critical", "confidence": 0.94,
        "model_version": "component_classifier-0.2.0-candidate",
        "head_key": "thermal_anomaly", "nerc_cip_classification": "public",
    }
    (site / "analysis" / "substation_detections.json").write_text(
        json.dumps([d]), encoding="utf-8")
    (site / "analysis" / "substation_summary.json").write_text(
        json.dumps({"site_id": "sub-1", "unpublishable_reasons": []}),
        encoding="utf-8")
    if verdicts:
        from tnv.substation_review import (
            REVIEW_QUEUE_DIRNAME, capture_substation_review_queue)
        q = capture_substation_review_queue(site)
        rq = site / REVIEW_QUEUE_DIRNAME
        rq.mkdir(parents=True, exist_ok=True)
        (rq / "substation_adjudications.json").write_text(
            json.dumps({"adjudications": {
                q.items[0].asset_key: {"verdict": "confirmed"}}}),
            encoding="utf-8")


def test_cli_writes_a_deliverable(tmp_path):
    from tnv.substation_screening import cli
    _seed(tmp_path)
    assert cli([str(tmp_path), "--not-looked-for", "corona"]) == 0
    assert (tmp_path / "deliverable_unpublishable" / "substation_screening"
            / "substation-screening-report.md").is_file()


def test_cli_REFUSES_without_the_not_looked_for_disclosure(tmp_path):
    """Exit 2, and nothing written."""
    from tnv.substation_screening import cli
    _seed(tmp_path)
    assert cli([str(tmp_path)]) == 2
    assert not (tmp_path / "deliverable_unpublishable").exists()


def test_cli_with_no_confirmations_writes_NOTHING_and_exits_1(tmp_path):
    """Not an error, and emphatically not a clean bill."""
    from tnv.substation_screening import cli
    _seed(tmp_path, verdicts=False)
    assert cli([str(tmp_path), "--not-looked-for", "corona"]) == 1
    assert not (tmp_path / "deliverable_unpublishable").exists()


def test_the_command_is_reachable_from_the_top_level_launcher():
    """A module an operator cannot invoke has not been delivered."""
    from tnv._top_launcher import _DELEGATIONS, _TOP_TABLE
    assert _DELEGATIONS["substation-screening"] == (
        "tnv.substation_screening", "cli")
    assert any(e.name == "substation-screening" for e in _TOP_TABLE)


# --------------------------------------------------------------------------
# asset_key must not reach the customer file
# --------------------------------------------------------------------------

BAY = "Bay 4 / 138kV / Breaker 4-3"
LEAKY_KEY = BAY + "|breaker|32.119900|-102.534600"


def test_the_asset_key_is_NOT_written_to_the_export(tmp_path):
    """It concatenates the bay designation with a ~0.11 m coordinate.

    Emitting it put BES topology in the customer file immediately below the
    fields designed to redact it: `redact_metadata_keys` removes top-level
    keys by exact name and `coordinate_precision_m` rounds lat/lon, and
    neither can see inside a composite string.
    """
    out = write_substation_screening_export(
        tmp_path, [entry(key=LEAKY_KEY)], site_name="S", flight_date="d",
        not_looked_for=NOT_LOOKED_FOR, examined=1,
        delivery_salt="delivery-2026-09-06-acme")
    body = (out.parent / "entries.json").read_text(encoding="utf-8")
    assert "asset_key" not in body
    assert "32.119900|-102.534600" not in body
    assert BAY + "|breaker" not in body


def test_a_salted_reference_is_emitted_instead(tmp_path):
    out = write_substation_screening_export(
        tmp_path, [entry(key=LEAKY_KEY)], site_name="S", flight_date="d",
        not_looked_for=NOT_LOOKED_FOR, examined=1,
        delivery_salt="delivery-2026-09-06-acme")
    rows = json.loads((out.parent / "entries.json").read_text(encoding="utf-8"))
    ref = rows["entries"][0]["finding_ref"]
    assert ref and BAY not in ref and "32.1199" not in ref


def test_rotating_the_salt_makes_references_unlinkable(tmp_path):
    a = entry(key=LEAKY_KEY).to_row(salt="delivery-A")
    b = entry(key=LEAKY_KEY).to_row(salt="delivery-B")
    assert a["finding_ref"] != b["finding_ref"]


def test_the_same_salt_gives_a_STABLE_reference(tmp_path):
    """A customer must be able to quote a reference back."""
    a = entry(key=LEAKY_KEY).to_row(salt="delivery-A")
    b = entry(key=LEAKY_KEY).to_row(salt="delivery-A")
    assert a["finding_ref"] == b["finding_ref"]


def test_without_a_salt_NO_reference_is_emitted(tmp_path):
    """An unsalted hash of a bay name plus coordinates is guessable in a few
    thousand tries — that looks like protection while providing none."""
    row = entry(key=LEAKY_KEY).to_row()
    assert "finding_ref" not in row
    assert "asset_key" not in row


def test_the_money_gate_still_sees_the_full_row(tmp_path):
    """A forbidden field must not slip through by being absent from the
    pseudonymised form."""
    e = entry(key=LEAKY_KEY)
    e.annual_revenue_loss_usd = 1.0
    with pytest.raises(ScreeningClaimError):
        write_substation_screening_export(
            tmp_path, [e], site_name="S", flight_date="d",
            not_looked_for=NOT_LOOKED_FOR, examined=1,
            delivery_salt="s")
