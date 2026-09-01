"""The same-frame gate must travel with the site's physics.

`DEFAULT_SAME_FRAME_EXCESS_K = 3.0` was derived at block 072 (wind 3.10 m/s).
A real 100% outage produces `eta*G/U` with Faiman `U = 25.0 + 6.84*v`, so the
signal SHRINKS as wind rises -- and above roughly 5 m/s the flat constant
exceeds it, i.e. the gate would reject the very faults it exists to protect.

Two-sided validation the gate does have (measured 2026-09-01):

    block 072, findings in operator-marked regions (7)   3.78 .. 8.47 K   pass
    block 087, the three delivered artifacts (3)        -1.05 .. +1.64 K  reject

3.0 K sits inside that gap. These tests defend the SHAPE of the derivation, not
that gap -- which is pinned by the block-072/087 numbers in the constant's own
comment.
"""
from __future__ import annotations

import pytest

from ml.inference.solar.thermal.uniform_anomaly import (
    DEFAULT_SAME_FRAME_EXCESS_K,
    SAME_FRAME_FRACTION_OF_EXPECTED,
    expected_outage_excess_k,
    same_frame_gate_for,
)

# eta derated for cell temperature, as the constant's comment states.
ETA_072, G_072, V_072 = 0.1781, 1012.0, 3.10
ETA_087, G_087, V_087 = 0.1747, 982.0, 3.58


def test_block_072_reproduces_the_documented_figure():
    assert expected_outage_excess_k(G_072, V_072, ETA_072) == pytest.approx(3.90, abs=0.02)


def test_block_087_reproduces_the_documented_figure():
    assert expected_outage_excess_k(G_087, V_087, ETA_087) == pytest.approx(3.47, abs=0.02)


def test_wind_shrinks_the_signal_which_is_the_dangerous_direction():
    """More wind = better cooling = smaller signal for the SAME fault."""
    calm = expected_outage_excess_k(G_087, 2.0, ETA_087)
    windy = expected_outage_excess_k(G_087, 8.0, ETA_087)
    assert windy < calm
    # And it crosses the flat constant inside the ordinary operating range.
    assert expected_outage_excess_k(G_087, 5.0, ETA_087) < DEFAULT_SAME_FRAME_EXCESS_K


def test_the_anchor_reproduces_the_flat_constant_at_block_072():
    """0.77 was chosen AT 072 as 3.0/3.90, not fitted at 087."""
    gate, warn = same_frame_gate_for(G_072, V_072, ETA_072)
    assert gate == pytest.approx(DEFAULT_SAME_FRAME_EXCESS_K, abs=0.02)
    assert warn is None


def test_the_gate_is_lowered_at_a_windier_site_not_raised():
    """🔴 Never raised above the flat default: this is a false-positive filter,
    not a detection threshold. A calm day does not license a stricter gate."""
    for v in (0.0, 1.0, 2.0, 3.0, 5.0, 10.0):
        gate, _ = same_frame_gate_for(G_087, v, ETA_087)
        assert gate <= DEFAULT_SAME_FRAME_EXCESS_K + 1e-9


def test_a_gate_above_the_physics_warns_loudly():
    """The case that motivated this: at 5 m/s the constant exceeds the signal."""
    gate, warn = same_frame_gate_for(G_087, 5.0, ETA_087)
    assert warn is not None and "EXCEEDS" in warn
    assert gate < expected_outage_excess_k(G_087, 5.0, ETA_087)


def test_the_087_artifacts_are_still_rejected_at_the_derived_gate():
    """Lowering the gate must not readmit the three measured artifacts."""
    gate, _ = same_frame_gate_for(G_087, V_087, ETA_087)
    for artifact in (-1.05, 1.17, 1.64):
        assert artifact < gate


def test_the_072_confirmed_findings_still_pass_at_the_derived_gate():
    """The tightest true positive in a marked region measured 3.78 K."""
    gate, _ = same_frame_gate_for(G_072, V_072, ETA_072)
    assert 3.78 > gate


@pytest.mark.parametrize("missing", [
    (None, V_087, ETA_087), (G_087, None, ETA_087), (G_087, V_087, None)])
def test_missing_inputs_fall_back_AND_say_so(missing):
    """⚠️ An unmeasured wind is exactly when the constant is most likely wrong,
    so the fallback must never be silent."""
    gate, warn = same_frame_gate_for(*missing)
    assert gate == DEFAULT_SAME_FRAME_EXCESS_K
    assert warn is not None and "falling back" in warn


def test_fraction_is_below_one_or_the_gate_is_a_detection_threshold():
    assert 0.0 < SAME_FRAME_FRACTION_OF_EXPECTED < 1.0
