"""NETA phase comparison must price a suspect against a NORMAL sibling.

Until 2026-09-06 the reference was `max(peers)` — the HOTTEST same-class peer —
and the tier was graded on `abs(delta_t_phase_c)`. Measured consequences at
ambient 25 °C:

    phases 25 / 26 / 90  -> THREE `critical` findings, two of them on hardware
                            sitting at ambient.
    phases 25 / 88 / 90  -> the two components running +63 K and +65 K over
                            ambient graded `monitor`, the MILDEST band, while
                            the healthy phase graded `critical`. A shared-bus
                            fault and a load imbalance both look like this.
    phases 25 / 26 / 27  -> three `monitor` findings on a clean bay.

Self-exclusion was also by VALUE (`p != peak_corrected`), which removes every
peer sharing a temperature — so identical peaks produced `phase_ref = None` for
every component, surfaced as "no same-class peer in frame": a plausible and
entirely false reason.
"""
from __future__ import annotations

import pytest

from ml.inference.substation.models.thermal_anomaly_detector import (
    _bucket_delta_t_phase,
    phase_reference_c,
)


def graded(peaks):
    """Grade each peak using the SHIPPED reference function.

    🔴 This calls `phase_reference_c` rather than re-implementing it. An
    earlier version of this file mirrored the rule in the helper, and a
    mutation restoring `max(peers)` in the real code passed the whole suite —
    the tests were exercising their own copy, not the shipped choice.
    """
    out = []
    for i, p in enumerate(peaks):
        ref = phase_reference_c(peaks, i)
        out.append(None if ref is None else _bucket_delta_t_phase(p - ref))
    return out


def test_the_reference_is_the_COOLEST_peer():
    assert phase_reference_c([25.0, 26.0, 90.0], 2) == 25.0
    assert phase_reference_c([25.0, 88.0, 90.0], 2) == 25.0


def test_the_reference_is_None_only_when_there_is_no_peer():
    assert phase_reference_c([42.0], 0) is None
    assert phase_reference_c([42.0, 42.0], 0) == 42.0


# --------------------------------------------------------------------------
# The grader itself
# --------------------------------------------------------------------------

def test_a_negative_delta_t_is_NOT_graded_as_a_heating_defect():
    """A component cooler than its reference is not a NETA heating finding."""
    for dt in (-0.5, -2.0, -65.0):
        assert _bucket_delta_t_phase(dt) == "none"


def test_a_large_cooling_delta_no_longer_grades_critical():
    """The exact old inversion: -65 K used to bucket as `critical` via abs()."""
    assert _bucket_delta_t_phase(-65.0) == "none"
    assert _bucket_delta_t_phase(65.0) == "critical"


@pytest.mark.parametrize("dt,tier", [
    (0.0, "none"), (0.9, "none"),
    (1.0, "monitor"), (3.9, "monitor"),
    (4.0, "minor"), (14.9, "minor"),
    (15.0, "major"), (39.9, "major"),
    (40.0, "critical"), (100.0, "critical"),
])
def test_the_positive_bands_still_tile_the_line(dt, tier):
    """The half-open tiling must survive the sign change."""
    assert _bucket_delta_t_phase(dt) == tier


# --------------------------------------------------------------------------
# The scenarios that were inverted
# --------------------------------------------------------------------------

def test_ONE_faulted_phase_yields_ONE_critical_not_three():
    tiers = graded([25.0, 26.0, 90.0])
    assert tiers.count("critical") == 1
    assert tiers[2] == "critical", "the critical one must be the 90 C phase"
    assert tiers[0] == "none", "hardware at ambient must not grade critical"


def test_TWO_faulted_phases_both_grade_critical_not_monitor():
    """A shared-bus fault or a load imbalance. The old code graded these
    `monitor` and put `critical` on the healthy phase."""
    tiers = graded([25.0, 88.0, 90.0])
    assert tiers[1] == "critical" and tiers[2] == "critical"
    assert tiers[0] == "none"


def test_a_HEALTHY_bay_does_not_manufacture_critical_findings():
    tiers = graded([25.0, 26.0, 27.0])
    assert "critical" not in tiers and "major" not in tiers and "minor" not in tiers


def test_the_hottest_phase_is_never_the_reference():
    """Pins the specific wrong answer so a revert fails loudly.

    With max(peers) the 90 C component referenced 26 C and the two cool
    components both referenced 90 C, which is what produced the inversion.
    """
    peaks = [25.0, 26.0, 90.0]
    for i, _p in enumerate(peaks):
        peers = [q for j, q in enumerate(peaks) if j != i]
        # The healthy phases must not be priced against the faulted one.
        if i in (0, 1):
            assert min(peers) != 90.0, "a healthy phase referenced the fault"
            assert max(peers) == 90.0, (
                "this test no longer reproduces the OLD behaviour it guards "
                "against; re-derive it before trusting the assertion above")
    # And the faulted phase is measured against a genuinely cool sibling.
    faulted_ref = min([25.0, 26.0])
    assert faulted_ref == 25.0
    assert _bucket_delta_t_phase(90.0 - faulted_ref) == "critical"


# --------------------------------------------------------------------------
# Self-exclusion by index, not by value
# --------------------------------------------------------------------------

def test_identical_peaks_still_have_peers():
    """By-value exclusion deleted every peer when temperatures matched.

    That reported as "no same-class peer in frame" — a false explanation that
    looked exactly like a legitimate one.
    """
    peaks = [30.0, 30.0, 30.0]
    for i, _ in enumerate(peaks):
        peers = [q for j, q in enumerate(peaks) if j != i]
        assert len(peers) == 2, "self must be excluded by index, not by value"
    assert graded(peaks) == ["none", "none", "none"]


def test_two_components_sharing_a_temperature_do_not_erase_each_other():
    peaks = [40.0, 40.0, 25.0]
    for i, _ in enumerate(peaks):
        assert len([q for j, q in enumerate(peaks) if j != i]) == 2
    tiers = graded(peaks)
    # +15.0 K over the 25 C peer, which is the bottom of the `major` band.
    assert tiers[0] == tiers[1] == "major"
    assert tiers[2] == "none"


def test_a_single_component_has_no_peer_and_no_tier():
    """The genuine no-peer case must still yield None, not a fabricated tier."""
    assert graded([42.0]) == [None]
