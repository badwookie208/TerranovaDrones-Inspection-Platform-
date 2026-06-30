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
    travel_surcharge,
)


# ---- travel_surcharge brackets ----

@pytest.mark.parametrize(
    "miles,expected",
    [
        (0, "0.00"),
        (49, "0.00"),     # just under the free bracket boundary
        (50, "500.00"),   # boundary: <50 free, ≥50 = mid
        (100, "500.00"),
        (200, "500.00"),  # boundary: ≤200 = mid, >200 = far
        (201, "1000.00"),
        (5000, "1000.00"),
    ],
)
def test_travel_surcharge_brackets(miles, expected):
    assert travel_surcharge(miles) == Decimal(expected)


# ---- solar formula (D9) ----

def _solar(**overrides) -> SolarQuoteInputs:
    base = dict(
        mw=50.0, inspections_per_year=1, travel_distance_miles=0, years=1
    )
    base.update(overrides)
    return SolarQuoteInputs(**base)


def test_solar_baseline_50mw_1insp_0mi():
    # (50 * 4 * 1) + (1 * 1500) + 0 = 1700
    assert compute_tier_base(_solar()) == Decimal("1700.00")


def test_solar_travel_just_crosses_into_mid_bracket():
    # 1700 + 500 (50 mi → mid)
    assert compute_tier_base(_solar(travel_distance_miles=50)) == Decimal("2200.00")


def test_solar_travel_far_bracket():
    # 1700 + 1000 (250 mi → far)
    assert compute_tier_base(_solar(travel_distance_miles=250)) == Decimal("2700.00")


def test_solar_multi_year_multi_inspection_mid_travel():
    # (100 * 4 * 3) + (2 * 1500) + 500 = 1200 + 3000 + 500 = 4700
    inputs = _solar(mw=100.0, years=3, inspections_per_year=2, travel_distance_miles=100)
    assert compute_tier_base(inputs) == Decimal("4700.00")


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
