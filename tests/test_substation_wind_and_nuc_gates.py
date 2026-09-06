"""Two blocking gates would have zeroed the first real substation flight.

Measured against the shipped gates before 2026-09-06, on realistic
Ohio-winter substation scenarios, FOUR OF FIVE produced zero detections:

    ideal: RTK, calm, NUC 2 min ago              usable
    Ohio winter typical: 4 m/s mean, 7 gust      ALL FRAMES BLOCKED
    breezy day: 3 m/s mean, 6 m/s gust           ALL FRAMES BLOCKED
    20 min into the flight (NUC at start)        ALL FRAMES BLOCKED
    no RTK base station                          ALL FRAMES BLOCKED

Both causes are in `BLOCKING_FLAGS`, which skips detect() entirely.

1. `check_wind` compared the GUST against ISO 18434-1's 5 m/s ceiling. That is
   a SUSTAINED-wind criterion; a gust is a transient the surface's thermal mass
   rides out. A 3 m/s mean with a 6 m/s gust is a calm day and it blocked.
2. `nuc_stale` was computed from ONE mission-wide `nuc_last_done_utc`, so it
   grows monotonically and blocks everything past minute 5 of a 20-40 minute
   survey. The threshold was never the problem; the model was — an uncooled
   microbolometer shutter-NUCs autonomously and DJI exposes no per-frame state.

Owner decision, taken with a real flight one month out: fix the wind reading,
demote NUC to a recorded warning. Neither reading is discarded.
"""
from __future__ import annotations

import pytest

from thermography.extract.substation import quality


class Amb:
    def __init__(self, avg=2.0, gust=4.0):
        self.wind_avg_m_per_s = avg
        self.wind_gust_m_per_s = gust


# --------------------------------------------------------------------------
# Wind: the ceiling is on SUSTAINED wind
# --------------------------------------------------------------------------

def test_a_calm_mean_with_a_high_gust_is_NOT_blocked():
    """The exact case that would have zeroed an Ohio winter flight."""
    flags = quality.check_wind(Amb(avg=3.0, gust=6.0))
    assert "wind_too_high" not in flags
    assert not (set(flags) & quality.BLOCKING_FLAGS)


def test_but_the_gust_is_still_RECORDED():
    """Dropping the reading would be the failure path producing 'fine'."""
    assert "wind_gusts_above_ceiling" in quality.check_wind(Amb(avg=3.0, gust=6.0))


def test_sustained_wind_over_the_ceiling_STILL_BLOCKS():
    flags = quality.check_wind(Amb(avg=6.0, gust=9.0))
    assert "wind_too_high" in flags
    assert "wind_too_high" in quality.BLOCKING_FLAGS


def test_the_ceiling_boundary_is_strictly_greater_than():
    assert quality.check_wind(Amb(avg=5.0, gust=5.0)) == []
    assert "wind_too_high" in quality.check_wind(Amb(avg=5.01, gust=5.0))


def test_an_ABSENT_wind_reading_is_flagged_not_passed():
    """Zero is a calm day; absent is an unmeasured one.

    Solar shipped a report printing "0 m/s - PASS" for a measurement IEC
    requires (#612). This is that pattern in the substation vertical.
    """
    flags = quality.check_wind(Amb(avg=None, gust=None))
    assert "wind_not_measured" in flags


def test_a_measured_zero_is_NOT_treated_as_absent():
    flags = quality.check_wind(Amb(avg=0.0, gust=0.0))
    assert "wind_not_measured" not in flags
    assert flags == []


def test_check_wind_returns_a_list_so_both_findings_survive():
    """Returning one flag could only report the blocking half."""
    flags = quality.check_wind(Amb(avg=6.0, gust=9.0))
    assert isinstance(flags, list)


# --------------------------------------------------------------------------
# NUC: recorded, not blocking
# --------------------------------------------------------------------------

def test_nuc_stale_is_NO_LONGER_a_blocking_flag():
    """It blocked 75-88% of a real survey off a mission-wide constant."""
    assert "nuc_stale" not in quality.BLOCKING_FLAGS


def test_nuc_stale_STILL_FIRES_as_a_soft_flag():
    """Demoted, not deleted — a genuinely stale NUC stays visible."""
    assert quality.check_nuc_age(quality.NUC_STALE_SECONDS + 1.0) == "nuc_stale"


def test_a_fresh_nuc_raises_nothing():
    assert quality.check_nuc_age(10.0) is None


def test_the_threshold_itself_is_unchanged():
    """The model was wrong, not the number; a smaller number would not help."""
    assert quality.NUC_STALE_SECONDS == 300.0


# --------------------------------------------------------------------------
# What must still block
# --------------------------------------------------------------------------

@pytest.mark.parametrize("flag", [
    "rtk_lost", "saturated", "target_emissivity_unreliable",
    "solar_blind_window_violation", "wind_too_high",
])
def test_the_remaining_blocking_flags_are_intact(flag):
    """Demoting two gates must not quietly relax the others."""
    assert flag in quality.BLOCKING_FLAGS


def test_the_new_soft_flags_are_registered_as_known():
    """An unregistered flag is invisible to anything enumerating them."""
    for f in ("wind_gusts_above_ceiling", "wind_not_measured"):
        assert f in quality.QUALITY_FLAGS
