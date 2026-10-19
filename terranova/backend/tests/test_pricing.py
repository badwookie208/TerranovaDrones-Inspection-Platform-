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
    solar_marginal_mw_charge,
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


# ---- solar per-inspection rate: two-part tariff with marginal brackets ----

@pytest.mark.parametrize(
    "mw,expected",
    [
        (1.0,    "2800.00"),   # minimum binds
        (9.99,   "2800.00"),   # minimum still binds ($2,798.40 built up)
        (10.0,   "2800.00"),   # exactly where it stops binding — CONTINUOUS
        (10.01,  "2801.00"),   # first dollar above the minimum
        (25.0,   "4300.00"),   # 1200 + 10*160 + 15*100
        (49.99,  "6799.00"),
        (50.0,   "6800.00"),   # 1200 + 1600 + 40*100
        (100.0, "10300.00"),   # + 50*70
        (250.0, "17050.00"),   # + 150*45
        (300.0, "20050.00"),   # + 50*60 (250+ held at the screening rate, 2026-10-19)
        (1000.0, "62050.00"),
    ],
)
def test_solar_per_inspection_rate(mw, expected):
    assert solar_per_inspection_rate(mw) == Decimal(expected)


# ---- ⭐ the structural guarantees, not just the numbers ----------------------

def test_price_never_decreases_as_a_site_grows():
    """🔴 THE DEFECT THIS MODEL EXISTS TO REMOVE.

    The old banded model made price a STEP function of capacity and every step
    went DOWN: a 10.1 MW site billed $599 LESS than a 9.9 MW one, and the same
    held at 50, 100 and 250 MW. Growth reduced the bill, so a customer paid more
    for a small site than a large one.

    ⚠️ This drives the WHOLE curve rather than spot-checking the bands, because
    a spot check only proves the points you happened to pick. Monotonicity is a
    property of the shape; test it as one.
    """
    prev = None
    mw = Decimal("0.5")
    while mw <= 600:
        price = compute_tier_base(_solar(mw=float(mw)))
        if prev is not None:
            assert price >= prev, f"price fell at {mw} MW: {prev} -> {price}"
        prev = price
        mw += Decimal("0.5")


@pytest.mark.parametrize("boundary", [10.0, 50.0, 100.0, 250.0])
def test_the_old_band_cliffs_are_gone(boundary):
    """Each old band edge dropped the price. Crossing must now cost more."""
    below = compute_tier_base(_solar(mw=boundary - 0.1))
    above = compute_tier_base(_solar(mw=boundary + 0.1))
    assert above > below, f"{boundary} MW still behaves like a cliff"


def test_the_minimum_binds_only_below_10mw_and_joins_continuously():
    """The floor must not introduce a NEW step where it stops binding.

    $1,200 mobilization + 10 x $160 = $2,800 exactly, so the minimum hands over
    to the marginal build-up at the same value rather than jumping.
    """
    assert solar_per_inspection_rate(9.99) == Decimal("2800.00")
    assert solar_per_inspection_rate(10.0) == Decimal("2800.00")
    assert solar_per_inspection_rate(10.01) > Decimal("2800.00")
    assert solar_per_inspection_rate(10.01) - Decimal("2800.00") < Decimal("2.00")


def test_brackets_are_marginal_not_banded():
    """A banded model would charge the top rate on every MW.

    At 100 MW a banded $70/MW would be $7,000 + mobilization; marginal is
    $1,200 + 10x160 + 40x100 + 50x70 = $10,300. Asserting the decomposition
    catches a refactor that silently reverts to "look up one rate".
    """
    assert solar_marginal_mw_charge(100.0) == (
        Decimal("10") * Decimal("160")
        + Decimal("40") * Decimal("100")
        + Decimal("50") * Decimal("70")
    )
    # ...and is strictly cheaper per MW than charging the first-bracket rate
    # on the whole site, which is what a volume discount MEANS.
    assert solar_marginal_mw_charge(100.0) < Decimal("100") * Decimal("160")


def test_no_small_site_gets_cheaper_than_the_model_it_replaced():
    """⚠️ GUARDS THE ONE SEGMENT THAT WAS ALREADY PRICED RIGHT.

    Sub-10 MW sites bill ~$566/MW today, inside the published $150-500/MW band.
    The marginal build-up alone would have UNDERCUT that (a 2 MW site would have
    dropped from $2,812 to ~$1,532), so the minimum exists to prevent a price
    cut nobody asked for.

    The old rate table is reproduced here ON PURPOSE: keeping the replaced
    implementation in the test as the reference is what makes "nothing got
    cheaper" a checkable claim rather than an assertion about remembered
    numbers.
    """
    def old_rate(mw: float) -> Decimal:
        for upper, rate in ((10.0, 2800), (50.0, 2200), (100.0, 1800), (250.0, 1500)):
            if mw < upper:
                return Decimal(rate)
        return Decimal(1200)

    for mw in (0.5, 1.0, 2.0, 5.0, 7.5, 9.0, 9.99):
        assert solar_per_inspection_rate(mw) >= old_rate(mw), f"{mw} MW got cheaper"


# ---- solar formula (D9) ----

def _solar(**overrides) -> SolarQuoteInputs:
    base = dict(
        mw=50.0, inspections_per_year=1, travel_distance_miles=0, years=1
    )
    base.update(overrides)
    return SolarQuoteInputs(**base)


def test_solar_baseline_50mw_1insp_0mi():
    # (50 * 6 * 1) + (1 * 6800) + 0 = 300 + 6800 = 7100
    # per-inspection at 50 MW = 1200 + 10*160 + 40*100 = 6800
    assert compute_tier_base(_solar()) == Decimal("7100.00")


def test_solar_travel_just_crosses_into_mid_bracket():
    # 7100 + 500 (50 mi → mid bracket)
    assert compute_tier_base(_solar(travel_distance_miles=50)) == Decimal("7600.00")


def test_solar_travel_long_bracket():
    # 7100 + 1000 (250 mi → long bracket, ≤500mi)
    assert compute_tier_base(_solar(travel_distance_miles=250)) == Decimal("8100.00")


def test_solar_travel_long_haul_per_mile():
    # 600 mi → 1000 + (100 * 0.50) = 1050 surcharge → 7100 + 1050 = 8150
    assert compute_tier_base(_solar(travel_distance_miles=600)) == Decimal("8150.00")


def test_solar_multi_year_multi_inspection_mid_travel():
    # per-inspection at 100 MW = 1200 + 1600 + 4000 + 50*70 = 10300
    # (100 * 6 * 3) + (2 * 10300) + 500 = 1800 + 20600 + 500 = 22900
    inputs = _solar(mw=100.0, years=3, inspections_per_year=2, travel_distance_miles=100)
    assert compute_tier_base(inputs) == Decimal("22900.00")


def test_solar_utility_scale_300mw():
    # per-inspection at 300 MW = 17050 + 50*60 = 20050
    # (300 * 6 * 1) + (4 * 20050) + 0 = 1800 + 80200 = 82000
    inputs = _solar(mw=300.0, inspections_per_year=4, travel_distance_miles=0)
    assert compute_tier_base(inputs) == Decimal("82000.00")


def test_the_volume_discount_survives_at_utility_scale():
    """⚠️ The point of scenario B was to stop the COLLAPSE, not to erase the
    discount. A 300 MW site must still price well under a 5 MW one per MW.
    """
    small = compute_tier_base(_solar(mw=5.0)) / Decimal("5")
    big = compute_tier_base(_solar(mw=300.0)) / Decimal("300")
    assert big < small / 4, "the volume discount disappeared"
    assert big > 0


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
