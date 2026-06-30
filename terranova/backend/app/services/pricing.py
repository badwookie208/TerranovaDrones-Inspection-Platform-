"""Pricing service — tier-base formulas + quick-add line-item templates.

Formulas locked in scoping memo `quote-system-arc-2026-06-30.md`
decisions D9 (solar) and D10 (substation). Both anchor to the public
`/pricing` page tiers so the internal quote tool never produces a
formula portion higher than what /pricing advertises (line items +
overrides may diverge per deal).

All math in `Decimal` to match `Numeric(12, 2)` storage and avoid
float-precision drift across migration / serialization / display.
"""
from __future__ import annotations

from decimal import Decimal

from app.schemas.quote import (
    QuoteInputs,
    SolarQuoteInputs,
    SubstationQuoteInputs,
)


_CENTS = Decimal("0.01")

# D9 (solar)
_SOLAR_MW_RATE = Decimal("4.00")           # $/MW/year
_SOLAR_PER_INSPECTION = Decimal("1500.00") # $/inspection

# D10 (substation) — matches public /pricing
_SUBSTATION_PLATFORM_FEE = Decimal("2400.00")  # annual flat
_SUBSTATION_PER_INSPECTION = Decimal("3500.00")  # $/substation/inspection

# Shared travel brackets (D9 + D10)
_TRAVEL_NEAR_MAX = 50    # miles; <50 = free
_TRAVEL_MID_MAX = 200    # miles; 50-200 inclusive = mid fee
_TRAVEL_MID_FEE = Decimal("500.00")
_TRAVEL_FAR_FEE = Decimal("1000.00")


def travel_surcharge(miles: int) -> Decimal:
    """Bracket lookup: free <50mi, $500 50-200mi, $1000 >200mi."""
    if miles < _TRAVEL_NEAR_MAX:
        return Decimal("0.00")
    if miles <= _TRAVEL_MID_MAX:
        return _TRAVEL_MID_FEE
    return _TRAVEL_FAR_FEE


def _compute_solar(inputs: SolarQuoteInputs) -> Decimal:
    subscription = Decimal(str(inputs.mw)) * _SOLAR_MW_RATE * Decimal(inputs.years)
    per_inspection = Decimal(inputs.inspections_per_year) * _SOLAR_PER_INSPECTION
    return subscription + per_inspection + travel_surcharge(inputs.travel_distance_miles)


def _compute_substation(inputs: SubstationQuoteInputs) -> Decimal:
    flights = (
        Decimal(inputs.substations)
        * Decimal(inputs.inspections_per_year)
        * _SUBSTATION_PER_INSPECTION
    )
    return _SUBSTATION_PLATFORM_FEE + flights + travel_surcharge(inputs.travel_distance_miles)


def compute_tier_base(inputs: QuoteInputs) -> Decimal:
    """Return tier-base price for a quote, rounded to cents."""
    if isinstance(inputs, SolarQuoteInputs):
        return _compute_solar(inputs).quantize(_CENTS)
    if isinstance(inputs, SubstationQuoteInputs):
        return _compute_substation(inputs).quantize(_CENTS)
    raise ValueError(f"unknown vertical inputs: {type(inputs).__name__}")


# Quick-add line-item templates surfaced by PR γ's form so the rep
# doesn't retype common labels. Amounts are entered per-quote (no
# fixed $ — those decisions are deferred per memo Q7).
QUICK_ADD_TEMPLATES: dict[str, list[str]] = {
    "solar": [
        "Special payload (UV / multispectral / LIDAR)",
        "Multi-year discount",
        "Expedited turnaround",
    ],
    "substation": [
        "NERC CIP compliance overhead",
        "UV corona inspection",
        "HV / EHV voltage premium",
        "Per-bay multiplier",
        "Multi-year discount",
        "Expedited turnaround",
    ],
}
