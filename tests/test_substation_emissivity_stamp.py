"""The extractor must record the emissivity it ACTUALLY applied.

`cal` starts as a copy of the site.toml calibration block, which carries an
operator-facing `assumed_emissivity_value`. The extractor IGNORES that value —
inversion uses `DEFAULT_UNIFORM_EMISSIVITY[assumed_emissivity_table_id]`. Until
2026-09-06 it never overwrote the operator's number, and
`ml.inference.substation.detect._resolve_assumed_emissivity` reads
`calibration["assumed_emissivity_value"]` FIRST and the provenance record
second — so the two-pass correction reversed an emissivity that was never
applied.

On the shipped fixture that is 0.85 reversed against 0.90 applied. Measured on
painted_steel (ε 0.95):

    apparent 30 °C -> 21.69 vs 25.93 correct   (-4.24 K)
    apparent 60 °C -> 50.86 vs 55.53           (-4.66 K)
    apparent 90 °C -> 80.04 vs 85.12           (-5.08 K)

Every absolute temperature and every `delta_t_ambient_c` read COOL — the
direction that HIDES faults — by more than the whole width of NETA's 1–3 K
"possible deficiency" band. It largely cancels on `delta_t_phase_c`, since
both peaks shift together.
"""
from __future__ import annotations

import pytest

from ml.inference.substation.models.thermal_anomaly_detector import (
    _two_pass_correct_temperature_c,
)
from thermography.extract.substation.emissivity import (
    DEFAULT_UNIFORM_EMISSIVITY,
)


def test_the_fixture_table_id_and_operator_value_genuinely_DISAGREE():
    """If these ever match, the tests below stop measuring anything."""
    assert DEFAULT_UNIFORM_EMISSIVITY["mixed_conservative"] == 0.90
    # the shipped example site.toml carries 0.85
    assert DEFAULT_UNIFORM_EMISSIVITY["mixed_conservative"] != 0.85


@pytest.mark.parametrize("apparent_c", [30.0, 60.0, 90.0])
def test_reversing_the_wrong_emissivity_biases_COOL(apparent_c):
    """Pins the direction. Cool is the dangerous direction: it hides faults."""
    eps_component = 0.95
    wrong = _two_pass_correct_temperature_c(apparent_c, 0.85, eps_component)
    right = _two_pass_correct_temperature_c(apparent_c, 0.90, eps_component)
    assert wrong < right, "the mismatch must bias COOL, not warm"
    assert (right - wrong) > 4.0, "and by more than NETA's whole bottom band"


def test_the_extractor_stamps_the_APPLIED_value_into_calibration():
    """The source fix: `cal` must describe what happened, not what was typed."""
    import inspect

    from thermography.extract.substation import thermal

    src = inspect.getsource(thermal.extract_thermal_frame)
    assert 'cal["assumed_emissivity_value"] = assumed_em_value' in src, (
        "the extractor must overwrite the operator's emissivity with the one "
        "it actually inverted with, or detect._resolve_assumed_emissivity "
        "reads the wrong number first")


def test_the_applied_value_comes_from_the_TABLE_not_the_operator_field():
    """Guards the other half: inversion is keyed by table id."""
    import inspect

    from thermography.extract.substation import thermal

    src = inspect.getsource(thermal.extract_thermal_frame)
    assert "assumed_em_value = DEFAULT_UNIFORM_EMISSIVITY[" in src


def test_agreement_makes_the_correction_a_no_op():
    """Sanity: when assumed == component, nothing should move."""
    for t in (30.0, 60.0, 90.0):
        assert _two_pass_correct_temperature_c(t, 0.90, 0.90) == pytest.approx(t)
