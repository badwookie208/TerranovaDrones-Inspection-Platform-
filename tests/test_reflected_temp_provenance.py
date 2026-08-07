"""A reflected temperature ASSUMED from ambient is recorded as assumed.

Reflected apparent temperature is the one radiometric input with no independent
reference on this platform. Left blank it becomes **0.0** downstream
(`_build_calibration`) — the value that made 100% of block 85's frames read
implausible and, since the run-fraction gate, blocks the run entirely. So the wizard
offers AMBIENT as the default instead.

🔑 But an assumption that looks like a measurement is its own failure. Ambient is
right for overcast and too HIGH under clear sky (a clear dry sky is radiatively far
colder than the air), which biases computed panel temperatures LOW — roughly 0.5 K per
K of Trefl error, measured on block 85. Block 072 uses Trefl = ambient and lands at
p50 56.1 °C, the LOW end of the 55-65 °C NOCT band: consistent with a mild
underestimate, and equally consistent with being correct. Nothing on this platform can
tell those apart.

⇒ The value is recorded, and so is the fact that it was assumed. Mirrors
`sun_elevation_from_frames` (#514), for the same reason: compliance must be able to
distinguish a computed or assumed gate input from a measured one.

⚠️ ΔT — and therefore detection and every IEC severity call — is near-independent of
Trefl (2.56 → 2.84 °C across Trefl 0-45). Only ABSOLUTE temperatures move, and those
are what a report prints.
"""
from __future__ import annotations

from pathlib import Path

from tnv.report import _build_conditions_table
from tnv.wizard.preflight import IECValidation, WizardAnswers, _project_to_toml


#: The wizard needs an IEC verdict to project; these tests are about
#: provenance, not gating, so a passing one keeps the subject isolated.
_OK = IECValidation(ok=True, failures=())


def _doc(**acq) -> dict:
    return {"acquisition": dict(acq)}


# --------------------------------------------------------------------------- #
# The flag reaches site.toml                                                   #
# --------------------------------------------------------------------------- #


def test_an_assumed_trefl_is_persisted_as_assumed() -> None:
    answers = WizardAnswers(reflected_temp_c=33.9, reflected_temp_from_ambient=True)

    doc = _project_to_toml({}, answers, _OK)

    assert doc["acquisition"]["reflected_temp_c"] == 33.9
    assert doc["acquisition"]["reflected_temp_from_ambient"] is True


def test_a_measured_trefl_carries_no_claim_about_its_origin() -> None:
    """🔴 Absence of the flag must mean "measured", so it must never be written on a
    value the operator actually measured."""
    answers = WizardAnswers(reflected_temp_c=12.0, reflected_temp_from_ambient=False)

    doc = _project_to_toml({}, answers, _OK)

    assert "reflected_temp_from_ambient" not in doc["acquisition"]


def test_measuring_it_later_clears_a_previous_assumption() -> None:
    """🔴 A stale `True` would claim a measured value was assumed — the annotation has
    to be cleared, not just skipped."""
    existing = _doc(reflected_temp_c=33.9, reflected_temp_from_ambient=True)
    answers = WizardAnswers(reflected_temp_c=8.5, reflected_temp_from_ambient=False)

    doc = _project_to_toml(existing, answers, _OK)

    assert doc["acquisition"]["reflected_temp_c"] == 8.5
    assert "reflected_temp_from_ambient" not in doc["acquisition"]


# --------------------------------------------------------------------------- #
# And the report says so                                                       #
# --------------------------------------------------------------------------- #


def test_the_report_states_that_it_was_assumed() -> None:
    """🔴 THE POINT. A customer's engineer reading the conditions table is entitled to
    know a radiometric input was assumed rather than measured."""
    rows = _build_conditions_table(
        _doc(reflected_temp_c=33.9, reflected_temp_from_ambient=True), Path("."))
    row = next(r for r in rows if "Reflected" in r["parameter"])

    assert "33.9" in row["measured"]
    assert "assumed" in row["measured"].lower()
    assert "sky not measured" in row["measured"].lower()


def test_the_report_does_not_annotate_a_measured_value() -> None:
    rows = _build_conditions_table(_doc(reflected_temp_c=12.0), Path("."))
    row = next(r for r in rows if "Reflected" in r["parameter"])

    assert row["measured"] == "12.0 C"
    assert "assumed" not in row["measured"].lower()


def test_the_annotation_does_not_change_the_pass_verdict() -> None:
    """Deliberate: `passed` tests for the 25/0 placeholder defaults. Assuming ambient
    is a provenance statement, not a compliance failure — IEC does not require Trefl
    to be measured per flight (see the reference memo). Changing the verdict here
    would silently re-grade every flight that uses the ambient convention.
    """
    assumed = _build_conditions_table(
        _doc(reflected_temp_c=33.9, reflected_temp_from_ambient=True), Path("."))
    measured = _build_conditions_table(_doc(reflected_temp_c=33.9), Path("."))

    a = next(r for r in assumed if "Reflected" in r["parameter"])
    m = next(r for r in measured if "Reflected" in r["parameter"])
    assert a["passed"] == m["passed"] is True
