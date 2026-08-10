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

# D9 REVISED 2026-06-30 evening. Original D9 was flat $4/MW/yr +
# $1500/inspection. The flat per-inspection was leaving real money on big jobs
# (100MW+ customer pays the same as a 5MW rooftop) and barely covering
# mobilization on small ones. Revised model raises platform to $6/MW/yr and
# tiers the per-inspection rate by site size, since flight day + analysis cost
# is mostly fixed. See scoping memo D9 for the full breakdown.
#
# ⚠️ CORRECTED 2026-08-09 — THE COMPETITOR ANCHOR THIS CITED DOES NOT EXIST.
# The removed text read "still well below Raptor Maps' ~$1.50-3.00/MW", and it
# justified the $4 -> $6 rise. Raptor Maps publishes NO pricing (enterprise
# custom quote, confirmed against their site + third-party reviews), so there
# was no figure to be below. The only public datapoint found is a 2022 forum
# post — a $300 minimum on a 2 MWdc array, i.e. ~$150/MW one-time — roughly
# 100x the number that was quoted here. Treat any "$X/MW vs Raptor" claim as
# unsourced until someone produces a real quote.
#
# What IS published (drone-industry surveys, 2025-26 — vendor content
# marketing, so directional only, not audited): utility-scale full-service
# aerial thermal runs ~$300-500/MW, with ~$150/MW quoted as the floor for
# large repeat contracts and $600+/MW for single-site rush work.
#
# 🔴 OPEN, NOT A BUG — the per-inspection fee is flat PER SITE, so effective
# $/MW collapses with size: ~$566/MW at 5 MW, ~$21/MW at 100 MW, ~$8/MW at
# 500 MW (one inspection/yr). Above ~25 MW that is below every published floor.
# The volume discount is deliberate, but its depth was set against the bad
# anchor above and has NOT been re-decided by the owner. Do not "fix" these
# numbers as a cleanup — repricing is an owner decision.
_SOLAR_MW_RATE = Decimal("6.00")           # $/MW/year (was 4.00)

# Size-tier per-inspection rate. The bands are a judgement call about where
# mobilization stops dominating, NOT a match to a competitor's published
# breakpoints — the earlier claim that they tracked "Raptor Maps + Heliolytics
# implied pricing" is withdrawn for the reason above. Volume discount trades
# unit margin for portfolio velocity on the big accounts.
_SOLAR_PER_INSPECTION_TIERS: list[tuple[float, Decimal]] = [
    (10.0,  Decimal("2800.00")),  # <10 MW   — mobilization dominates
    (50.0,  Decimal("2200.00")),  # 10-50 MW
    (100.0, Decimal("1800.00")),  # 50-100 MW
    (250.0, Decimal("1500.00")),  # 100-250 MW
    # 250+ MW → _SOLAR_PER_INSPECTION_FLOOR
]
_SOLAR_PER_INSPECTION_FLOOR = Decimal("1200.00")  # 250+ MW utility-scale


def solar_per_inspection_rate(mw: float) -> Decimal:
    """Return the $/inspection rate for a site of the given capacity."""
    for upper, rate in _SOLAR_PER_INSPECTION_TIERS:
        if mw < upper:
            return rate
    return _SOLAR_PER_INSPECTION_FLOOR


# D10 (substation) — unchanged. Founder kept flat per 2026-06-30 evening
# pricing review (no firm voltage/NERC/bay numbers yet; surcharges stay
# as quick-add line items until quote volume gives real pricing signal).
_SUBSTATION_PLATFORM_FEE = Decimal("2400.00")  # annual flat
_SUBSTATION_PER_INSPECTION = Decimal("3500.00")  # $/substation/inspection

# Shared travel brackets. Long-haul tail added 2026-06-30 evening to cover
# real DOT + lodging cost on >500mi engagements (founder's drivable region
# expanded post-founder-context-amendment per Move #2 memo).
_TRAVEL_NEAR_MAX = 50    # miles; <50 = free
_TRAVEL_MID_MAX = 200    # miles; 50-200 inclusive = mid fee
_TRAVEL_LONG_MAX = 500   # miles; 200-500 inclusive = long fee
_TRAVEL_MID_FEE = Decimal("500.00")
_TRAVEL_LONG_FEE = Decimal("1000.00")
_TRAVEL_LONGHAUL_RATE = Decimal("0.50")  # $/mi over 500


def travel_surcharge(miles: int) -> Decimal:
    """Bracket lookup with long-haul tail.

    Free <50mi · $500 (50-200mi) · $1000 (200-500mi) ·
    $1000 + $0.50/mi over 500mi (long-haul DOT + lodging).
    """
    if miles < _TRAVEL_NEAR_MAX:
        return Decimal("0.00")
    if miles <= _TRAVEL_MID_MAX:
        return _TRAVEL_MID_FEE
    if miles <= _TRAVEL_LONG_MAX:
        return _TRAVEL_LONG_FEE
    overage = Decimal(miles - _TRAVEL_LONG_MAX) * _TRAVEL_LONGHAUL_RATE
    return _TRAVEL_LONG_FEE + overage


def _compute_solar(inputs: SolarQuoteInputs) -> Decimal:
    subscription = Decimal(str(inputs.mw)) * _SOLAR_MW_RATE * Decimal(inputs.years)
    per_insp_rate = solar_per_inspection_rate(inputs.mw)
    per_inspection = Decimal(inputs.inspections_per_year) * per_insp_rate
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
        "Drone-mounted EL inspection",
        "Vegetation encroachment overlay",
        "Same-day initial findings",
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
