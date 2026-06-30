"""Pricing formula unit tests — Quote arc PR β.1.

Pins the locked D9 (solar) + D10 (substation) formulas at boundary
inputs and a few mid-range cases. All values in Decimal to match
storage precision.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.schemas.quote import SolarQuoteInputs, SubstationQuoteInputs
from app.services.pricing import (
    QUICK_ADD_TEMPLATES,
    compute_tier_base,
    solar_per_inspection_rate,
    travel_surcharge,
)


# ---- travel_surcharge brackets ----

@pytest.mark.parametrize(
    "miles,expected",
    [
        (0, "0.00"),
        (49, "0.00"),       # just under the free bracket boundary
        (50, "500.00"),     # boundary: <50 free, ≥50 = mid
        (100, "500.00"),
        (200, "500.00"),    # boundary: ≤200 = mid, >200 = long
        (201, "1000.00"),
        (500, "1000.00"),   # boundary: ≤500 = long, >500 = long-haul
        (501, "1000.50"),   # +$0.50 for 1 mi over
        (600, "1050.00"),   # 100 mi × $0.50 = $50 over base
        (1000, "1250.00"),  # 500 mi × $0.50 = $250 over base
    ],
)
def test_travel_surcharge_brackets(miles, expected):
    assert travel_surcharge(miles) == Decimal(expected)


# ---- solar size-tier per-inspection rate ----

@pytest.mark.parametrize(
    "mw,expected",
    [
        (1.0,    "2800.00"),
        (9.99,   "2800.00"),  # just under <10 band cap
        (10.0,   "2200.00"),  # boundary: 10 MW jumps to next band
        (49.99,  "2200.00"),
        (50.0,   "1800.00"),
        (99.99,  "1800.00"),
        (100.0,  "1500.00"),
        (249.99, "1500.00"),
        (250.0,  "1200.00"),  # floor band kicks in
        (1000.0, "1200.00"),
    ],
)
def test_solar_per_inspection_rate_tiers(mw, expected):
    assert solar_per_inspection_rate(mw) == Decimal(expected)


# ---- solar formula (D9) ----

def _solar(**overrides) -> SolarQuoteInputs:
    base = dict(
        mw=50.0, inspections_per_year=1, travel_distance_miles=0, years=1
    )
    base.update(overrides)
    return SolarQuoteInputs(**base)


def test_solar_baseline_50mw_1insp_0mi():
    # (50 * 6 * 1) + (1 * 1800) + 0 = 300 + 1800 = 2100
    # NB: 50 MW lands at the 50-100 band cutover ($1800/insp), not the
    # 10-50 band — formula uses `mw < upper` so 50.0 → 50-100 band.
    assert compute_tier_base(_solar()) == Decimal("2100.00")


def test_solar_travel_just_crosses_into_mid_bracket():
    # 2100 + 500 (50 mi → mid bracket)
    assert compute_tier_base(_solar(travel_distance_miles=50)) == Decimal("2600.00")


def test_solar_travel_long_bracket():
    # 2100 + 1000 (250 mi → long bracket, ≤500mi)
    assert compute_tier_base(_solar(travel_distance_miles=250)) == Decimal("3100.00")


def test_solar_travel_long_haul_per_mile():
    # 600 mi → 1000 + (100 * 0.50) = 1050 surcharge → 2100 + 1050 = 3150
    assert compute_tier_base(_solar(travel_distance_miles=600)) == Decimal("3150.00")


def test_solar_multi_year_multi_inspection_mid_travel():
    # 100 MW lands in the 100-250 band ($1500/insp per the `mw < upper` boundary).
    # (100 * 6 * 3) + (2 * 1500) + 500 = 1800 + 3000 + 500 = 5300
    inputs = _solar(mw=100.0, years=3, inspections_per_year=2, travel_distance_miles=100)
    assert compute_tier_base(inputs) == Decimal("5300.00")


def test_solar_utility_scale_300mw_uses_floor_rate():
    # 300 MW → floor band ($1200/insp). 4 inspections, no travel:
    # (300 * 6 * 1) + (4 * 1200) + 0 = 1800 + 4800 = 6600
    inputs = _solar(mw=300.0, inspections_per_year=4, travel_distance_miles=0)
    assert compute_tier_base(inputs) == Decimal("6600.00")


def test_solar_descriptive_fields_do_not_affect_price():
    """D9: acreage, panel_count, array_type, vendor_mix are descriptive only."""
    base = compute_tier_base(_solar())
    with_extras = compute_tier_base(
        _solar(
            acreage=300.0,
            panel_count=12_000,
            array_type="tracker",
            vendor_mix="multi",
        )
    )
    assert base == with_extras


# ---- substation formula (D10) ----

def _sub(**overrides) -> SubstationQuoteInputs:
    base = dict(substations=1, inspections_per_year=1, travel_distance_miles=0, years=1)
    base.update(overrides)
    return SubstationQuoteInputs(**base)


def test_substation_baseline_1sub_1insp_0mi():
    # 2400 + (1 * 1 * 3500) + 0 = 5900
    assert compute_tier_base(_sub()) == Decimal("5900.00")


def test_substation_multi_sub_multi_insp_mid_travel():
    # 2400 + (3 * 2 * 3500) + 500 = 2400 + 21000 + 500 = 23900
    inputs = _sub(substations=3, inspections_per_year=2, travel_distance_miles=75)
    assert compute_tier_base(inputs) == Decimal("23900.00")


def test_substation_descriptive_fields_do_not_affect_price():
    """D10: bay_count, voltage_class, nerc_cip_scope are descriptive only.
    Surcharges become quick-add line items per memo (Q7 deferred)."""
    base = compute_tier_base(_sub())
    with_extras = compute_tier_base(
        _sub(bay_count=12, voltage_class="hv", nerc_cip_scope="bcsi")
    )
    assert base == with_extras


# ---- quick-add templates ----

def test_quick_add_templates_keyed_by_vertical():
    assert set(QUICK_ADD_TEMPLATES.keys()) == {"solar", "substation"}


def test_quick_add_templates_solar_includes_new_add_ons():
    """EL inspection + same-day initial findings + vegetation overlay added
    in the 2026-06-30 evening pricing revision."""
    labels = QUICK_ADD_TEMPLATES["solar"]
    assert any("EL inspection" in label for label in labels)
    assert any("Same-day initial findings" in label for label in labels)
    assert any("Vegetation encroachment" in label for label in labels)


def test_quick_add_templates_solar_includes_special_payload():
    """The special-payload template is the load-bearing one — it replaced
    the formula's payload-type input per memo D6+D9."""
    labels = QUICK_ADD_TEMPLATES["solar"]
    assert any("Special payload" in label for label in labels)


def test_quick_add_templates_substation_includes_nerc_and_uv():
    """Both are deliberately line-item add-ons per memo D10."""
    labels = QUICK_ADD_TEMPLATES["substation"]
    assert any("NERC CIP" in label for label in labels)
    assert any("UV corona" in label for label in labels)
