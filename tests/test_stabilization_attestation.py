"""The IEC stabilization row must state the record, never assert a confirmation.

🔴 WHAT IT REPLACED. The row was a literal::

    "measured": "Confirmed by operator",
    "passed": True,

asserted unconditionally, so **every report ever generated claimed this IEC
conformance item had been confirmed and PASSED** regardless of whether anyone
confirmed anything. The demo site proves it was not merely unverified but
false: its ``[pre_flight_gate]`` records ``bypass = true`` ("site pre-dates the
pre-flight gate"), and the deliverable still said "Confirmed by operator".

Third instance of this shape in a week — #571 (a fabricated sun elevation),
#590/#591 (a config constant printed under a column headed *measured*) — which
is why the assertions below are about PROVENANCE, not formatting.

⭐ The dangerous direction is one-way. A missing attestation rendering as PASS
is a false compliance claim in a customer deliverable; a present one rendering
as "not recorded" is merely unhelpful. So the default is FAIL CLOSED, and the
tests that matter are the ones proving an absent or malformed record cannot
become a pass.
"""
from __future__ import annotations

import pytest

from tnv.report import _stabilization_row

STAB_MIN = 15


def _row(gate: dict | None) -> dict:
    cfg = {} if gate is None else {"pre_flight_gate": gate}
    return _stabilization_row(cfg, STAB_MIN)


# --------------------------------------------------------------------------- #
# ⭐ Nothing recorded must never read as confirmed                              #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("gate", [
    None,                                   # no block at all
    {},                                     # empty block
    {"bypass": False},                      # gate applied, nobody confirmed
    {"confirmed_by": ""},                   # present but blank
    {"confirmed_by": "   "},                # whitespace only
    {"confirmed_at_utc": "2026-05-18T14:22Z"},   # a time, but no person
])
def test_an_unrecorded_attestation_fails_closed(gate):
    row = _row(gate)
    assert row["passed"] is False
    assert row["measured"] == "Not recorded"
    assert "Confirmed by" not in row["measured"]


def test_the_old_literal_is_gone(tmp_path):
    """🔴 Regression pin. The exact string that used to be asserted for every
    flight must not appear when nothing was recorded."""
    assert _row(None)["measured"] != "Confirmed by operator"


@pytest.mark.parametrize("junk", ["true", "false", 1, "yes", [1], {"a": 1}])
def test_a_truthy_non_boolean_bypass_does_not_launder_the_row(junk):
    """⚠️ A hand-edited site.toml can carry anything, and the string "false" is
    TRUTHY. Only a real boolean True is a bypass; everything else is an
    unrecorded attestation and must fail closed.
    """
    row = _row({"bypass": junk})
    assert row["passed"] is False, f"bypass={junk!r} was accepted as a bypass"
    assert row["measured"] == "Not recorded"


# --------------------------------------------------------------------------- #
# The three real states                                                        #
# --------------------------------------------------------------------------- #


def test_a_confirmed_attestation_names_the_person():
    row = _row({"confirmed_by": "J. Martinez"})
    assert row["passed"] is True
    assert "J. Martinez" in row["measured"]


def test_a_confirmed_attestation_carries_the_timestamp_when_present():
    row = _row({"confirmed_by": "J. Martinez",
                "confirmed_at_utc": "2026-05-18T14:22Z"})
    assert row["passed"] is True
    assert "J. Martinez" in row["measured"]
    assert "2026-05-18T14:22Z" in row["measured"]


def test_an_explicit_bypass_is_neutral_and_states_its_reason():
    """⭐ NEITHER pass NOR fail. A bypass is a reasoned, attributable decision
    recorded at intake — printing DEVIATION for it would be as misleading as
    the old unconditional PASS, in the other direction."""
    row = _row({"bypass": True, "bypass_reason": "historical inspection"})
    assert row["passed"] is None
    assert "bypassed" in row["measured"].lower()
    assert "historical inspection" in row["measured"]


def test_a_bypass_with_no_reason_still_says_it_was_bypassed():
    row = _row({"bypass": True})
    assert row["passed"] is None
    assert "bypassed" in row["measured"].lower()


def test_a_confirmation_wins_over_a_stray_bypass_flag():
    """If someone actually confirmed, that is the stronger fact."""
    row = _row({"confirmed_by": "J. Martinez", "bypass": True})
    assert row["passed"] is True
    assert "J. Martinez" in row["measured"]


# --------------------------------------------------------------------------- #
# The three states must stay DISTINGUISHABLE                                   #
# --------------------------------------------------------------------------- #


def test_the_three_states_are_all_different():
    """Guards the guard: if two states ever collapsed to the same rendering,
    every assertion above could still pass while the report lost the
    distinction that is the entire point of this row."""
    confirmed = _row({"confirmed_by": "J. Martinez"})
    bypassed = _row({"bypass": True, "bypass_reason": "historical"})
    missing = _row(None)

    passeds = [confirmed["passed"], bypassed["passed"], missing["passed"]]
    assert passeds == [True, None, False]

    texts = {confirmed["measured"], bypassed["measured"], missing["measured"]}
    assert len(texts) == 3, f"two states render identically: {texts}"


def test_the_required_column_still_states_the_threshold():
    """The row must keep saying what the standard asks for, not just what
    happened — a conformance table with no requirement is not one."""
    assert f">= {STAB_MIN} min" in _row(None)["required"]
    assert "MPP" in _row(None)["required"]
