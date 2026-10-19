"""Thermal screening tier — the price for the product that has shipped.

Owner decisions 2026-10-19 (`docs/scoping/screening-price-2026-10-19.md`):
$60/MW per scan billed on MW flown, floored at the $2,800 engagement minimum,
no annual platform fee; and the census 250+ bracket raised from $30 to $60 so
a full census is never priced below a screening scan of the same site.

🔴 Both curves are driven end to end, not spot-checked. #603 found a per-site
step function that made a bigger site cheaper; the screening-vs-census
inversion is the same defect in a different shape and must not re-enter.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.schemas.quote import SolarQuoteInputs
from app.services.pricing import (
    _SCREENING_MW_RATE,
    _SOLAR_MIN_PER_INSPECTION,
    compute_tier_base,
    screening_per_inspection_rate,
    solar_per_inspection_rate,
)


def _screening(**over):
    base = dict(mw=50.0, inspections_per_year=1, travel_distance_miles=0, service="screening")
    base.update(over)
    return SolarQuoteInputs(**base)


def _census(**over):
    base = dict(mw=50.0, inspections_per_year=1, travel_distance_miles=0)
    base.update(over)
    return SolarQuoteInputs(**base)


# ---- the owner's numbers ----

def test_the_rate_is_the_owner_approved_figure():
    assert _SCREENING_MW_RATE == Decimal("60.00")


@pytest.mark.parametrize(
    "mw,expected",
    [
        (0.5,      "2800.00"),   # floor
        (3.11,     "2800.00"),   # one Permian block as recorded (placeholder MW): floor binds
        (46.66,    "2800.00"),   # $2,799.60 built up — floor still binds
        (46.6666,  "2800.00"),   # $2,799.996 built up — the last point where the floor binds
        (46.67,    "2800.20"),   # first cents above the floor
        (100.0,    "6000.00"),
        (420.0,   "25200.00"),   # the repo's whole-site figure — NOT a billing basis, see memo
        (520.0,   "31200.00"),
    ],
)
def test_screening_per_scan(mw, expected):
    assert screening_per_inspection_rate(mw) == Decimal(expected)


def test_the_floor_joins_continuously_not_as_a_step():
    at = screening_per_inspection_rate(Decimal("2800") / Decimal("60"))
    just_above = screening_per_inspection_rate(float(Decimal("2800") / Decimal("60")) + 0.01)
    assert at == _SOLAR_MIN_PER_INSPECTION
    assert just_above - at < Decimal("1.00")


def test_the_curve_never_falls_as_more_mw_are_flown():
    prev = screening_per_inspection_rate(0.1)
    mw = 0.1
    while mw < 2000:
        mw = round(mw + 0.1, 1)
        cur = screening_per_inspection_rate(mw)
        assert cur >= prev, f"bill FELL between {mw - 0.1:.1f} and {mw:.1f} MW"
        prev = cur


# ---- no platform fee, nothing recurs ----

def test_screening_has_no_platform_fee_so_years_do_not_change_the_price():
    one = compute_tier_base(_screening(mw=100.0, years=1))
    five = compute_tier_base(_screening(mw=100.0, years=5))
    assert one == five == Decimal("6000.00")


def test_each_scan_is_billed_once():
    assert compute_tier_base(_screening(mw=100.0, inspections_per_year=2)) == Decimal("12000.00")


def test_travel_applies_to_screening_like_any_other_job():
    assert compute_tier_base(_screening(mw=100.0, travel_distance_miles=250)) == Decimal("7000.00")


# ---- the default is census and census did not move except where intended ----

def test_service_defaults_to_census_so_existing_quotes_keep_their_meaning():
    assert SolarQuoteInputs(mw=50.0, inspections_per_year=1, travel_distance_miles=0).service == "census"
    assert compute_tier_base(_census()) == Decimal("7100.00")   # the pre-existing 50 MW baseline


def test_descriptive_fields_do_not_affect_a_screening_price():
    plain = compute_tier_base(_screening())
    dressed = compute_tier_base(_screening(acreage=120.5, panel_count=90_000, array_type="tracker", vendor_mix="multi"))
    assert plain == dressed


# ---- the inversion that must never come back ----

def test_a_full_census_is_never_cheaper_than_a_screening_scan_of_the_same_site():
    """The lesser product must not cost more than the fuller one at ANY size.
    Equality is allowed only where both engagement floors bind (< 10 MW)."""
    mw = 0.5
    while mw < 2000:
        census = solar_per_inspection_rate(mw)
        screening = screening_per_inspection_rate(mw)
        assert census >= screening, f"census {census} < screening {screening} at {mw} MW"
        if mw > 10.0:
            assert census > screening, f"census not strictly above screening at {mw} MW"
        mw = round(mw + 0.5, 1)


def test_the_census_margin_over_screening_is_at_least_the_gap_at_250mw():
    """With the 250+ bracket held at the screening rate the gap can shrink only
    on 100–250 MW ($45 < $60) and bottoms out at 250 MW. Pin that floor."""
    assert solar_per_inspection_rate(250.0) - screening_per_inspection_rate(250.0) == Decimal("2050.00")
    # Literal anchor in the loop too — comparing against a value the same two
    # functions produce would pass under a shared bug. 10,000 MW is the schema max.
    for mw in (100.0, 250.0, 318.0, 420.0, 520.0, 1000.0, 5000.0, 10_000.0):
        assert solar_per_inspection_rate(mw) - screening_per_inspection_rate(mw) >= Decimal("2050.00")


def test_all_in_census_dollars_per_mw_still_declines_across_band_edges():
    """The marginal column steps UP at 250 MW ($45 -> $60) on purpose; what a
    customer pays per MW all-in must still fall as the site grows."""
    edges = [10.0, 50.0, 100.0, 250.0, 1000.0]
    per_mw = [solar_per_inspection_rate(e) / Decimal(str(e)) for e in edges]
    assert all(b <= a for a, b in zip(per_mw, per_mw[1:])), per_mw
