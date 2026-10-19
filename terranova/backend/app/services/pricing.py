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
# ✅ RESOLVED 2026-08-09 by the owner — scenario B of the utility-scale model.
# The flat per-SITE fee described above is replaced by a two-part tariff below,
# so effective $/MW no longer collapses: ~$406/MW at 5 MW, ~$178 at 25 MW,
# ~$109 at 100 MW, ~$55 at 500 MW. Small/mid book moves ~1.4x, utility ~6x, and
# the volume discount survives — 250 MW+ still prices under the published floor.
_SOLAR_MW_RATE = Decimal("6.00")           # $/MW/year (was 4.00)

#: Fixed cost of showing up: flight day, mobilization, fixed analysis setup.
#: Charged on every inspection regardless of site size.
_SOLAR_MOBILIZATION = Decimal("1200.00")

#: MARGINAL $/MW brackets — each rate applies only to the MW *inside* its band,
#: the way income-tax brackets do. `(upper_bound_mw, rate)`; `None` = unbounded.
#:
#: 🔴 MARGINAL, NOT BANDED, AND THAT IS THE POINT. The previous model looked up
#: ONE flat per-site fee by size band, making price a STEP function of capacity
#: — and every step went DOWN. A 10.1 MW site billed $599 LESS than a 9.9 MW
#: one, and the same held at 50, 100 and 250 MW: growth made the bill fall, so a
#: customer paid more for a small site than a large one. Marginal brackets
#: cannot do that. The total is a sum of non-negative terms in MW, so it is
#: monotonic BY CONSTRUCTION rather than by choosing agreeable numbers — which
#: is why the guard test drives the whole curve instead of spot-checking bands.
_SOLAR_MW_BRACKETS: list[tuple[float | None, Decimal]] = [
    (10.0,  Decimal("160.00")),   # first 10 MW
    (50.0,  Decimal("100.00")),   # 10-50
    (100.0, Decimal("70.00")),    # 50-100
    (250.0, Decimal("45.00")),    # 100-250
    (None,  Decimal("60.00")),    # 250+ — held at the screening rate, see below
]
#: ⚠️ The 250+ bracket is $60, not the $30 scenario B chose, since 2026-10-19.
#: With the screening tier at a flat $60/MW the old $30 tail made a FULL census
#: cheaper per scan than a SCREENING scan of the same site above ~318 MW — the
#: lesser product priced above the fuller one, the inversion #603 removed in a
#: different shape. Holding the tail at the screening rate keeps census at least
#: $2,050 above screening at every size (the gap at 250 MW) by construction;
#: `tests/test_screening_pricing.py` drives both curves. The step from $45 to
#: $60 at 250 MW is deliberate and explained on the public page: the marginal
#: column no longer declines monotonically, but the ALL-IN $/MW still does
#: (mobilization and the cheaper lower brackets are shared by every MW above).
#: ⚠️ Knock-on, recorded 2026-10-19: `commissioning_per_inspection_rate` is
#: census × 1.21 on the per-MW part BY DESIGN ("not a different product — a
#: stricter capture"), so every MW above 250 on an acceptance job moved from
#: $36.30 to $72.60 as well (+$6,171 per inspection at 420 MW). Pinned in
#: `tests/test_commissioning_pricing.py`; reverse by decoupling, not by hand.

#: Minimum per-inspection charge. Below ~10 MW the marginal build-up comes to
#: less than the old flat <10 MW fee, so without this the SMALLEST sites would
#: get cheaper — a price cut to the one segment already priced correctly (5 MW
#: bills ~$566/MW today, inside the published band). It binds only under 10 MW,
#: and at exactly 10 MW it equals mobilization + the first bracket
#: ($1,200 + 10 x $160 = $2,800), so the curve is CONTINUOUS where it stops
#: binding instead of stepping — the defect this model exists to remove.
_SOLAR_MIN_PER_INSPECTION = Decimal("2800.00")


def solar_marginal_mw_charge(mw: float) -> Decimal:
    """Sum the marginal per-MW brackets up to ``mw``."""
    total = Decimal("0.00")
    lower = Decimal("0.00")
    mw_d = Decimal(str(mw))
    for upper, rate in _SOLAR_MW_BRACKETS:
        cap = mw_d if upper is None else min(mw_d, Decimal(str(upper)))
        if cap > lower:
            total += (cap - lower) * rate
        lower = cap
        if upper is not None and mw_d <= Decimal(str(upper)):
            break
    return total


def solar_per_inspection_rate(mw: float) -> Decimal:
    """Return the $/inspection charge for a site of the given capacity.

    Two-part tariff — fixed mobilization plus a declining marginal per-MW
    rate — floored at the minimum engagement fee.
    """
    return max(
        _SOLAR_MIN_PER_INSPECTION,
        _SOLAR_MOBILIZATION + solar_marginal_mw_charge(mw),
    )


#: THERMAL SCREENING — the product that has actually shipped (Ørsted Permian
#: block 087, Issues 1 and 2; `docs/scoping/screening-product-2026-08-22.md`,
#: `docs/scoping/screening-price-2026-10-19.md`). A human-confirmed list of
#: warm modules in the FLOWN area: ΔT with its band, paired crops, a GPS marker
#: inside a stated ±15 m disc, a map, an XLSX, the flown-area statement and a
#: list of what was not screened. Not a census: no count, no loss figure.
#:
#: Owner decision 2026-10-19: **$60 per MWdc per scan, billed on the MWdc
#: actually flown and delivered** (never site nameplate — no block's full
#: coverage has ever been measured; 087 sortie 1 was 43 % of the area its
#: three sorties covered), floored at the same $2,800 engagement minimum as
#: census, and
#: NO annual platform fee (there is no portal behind this product). The rate
#: was set ~15 % under an incumbent's per-module census price for this
#: customer, a market reference held outside the repo; the deliverable is
#: narrower than that reference, which is why it undercuts rather than matches.
#:
#: 🔴 Billing basis matters more than the rate. A whole-site invoice for
#: block-level work is the completeness overclaim the screening product exists
#: to avoid; the quote names the blocks and the MWdc source.
_SCREENING_MW_RATE = Decimal("60.00")   # $/MWdc flown, per scan (DC nameplate — the industry's basis)


def screening_per_inspection_rate(mw: float) -> Decimal:
    """$/scan for thermal screening of ``mw`` megawatts actually flown.

    Flat per-MW rate floored at the engagement minimum. Monotonic by
    construction (a max of two non-decreasing terms) and CONTINUOUS where the
    floor stops binding: 2,800 / 60 = 46.67 MW. No mobilization term — below
    the floor the minimum stands in for it, above it the owner priced the flat
    rate to carry it.
    """
    return max(_SOLAR_MIN_PER_INSPECTION, Decimal(str(mw)) * _SCREENING_MW_RATE)


#: Flight-time multiplier for IEC-grade ground sample distance.
#:
#: 🔑 DERIVED FROM GEOMETRY, NOT CHOSEN. Ground swath scales with altitude, so
#: area covered per flight-hour scales with altitude SQUARED. Our standard
#: template flies 22.9 m for 3.3 cm/px (`sites/*/site.toml`); IEC TS 62446-3
#: prefers 3.0 cm/px, which is 20.8 m. (20.8/22.9)^2 = 0.825 area per hour,
#: so flight time x 1.21.
#:
#: ⭐ AND WE ARE ALREADY MOST OF THE WAY THERE. SiteMark flies 35 m for 5 cm/px
#: and drops to 23 m "to comply with the 3cm/pix resolution" — for them the same
#: step costs (23/35)^2 -> x2.32 flight time, nearly double ours. They price
#: IEC/Commissioning as a GSD upgrade tier ("3cm if doing an IEC or Commissioning
#: inspection"). We fly low as standard, so the premium is margin rather than
#: recovered cost.
_IEC_GSD_FLIGHT_MULTIPLIER = Decimal("1.21")
"""Applies to the PER-MW work only.

⚠️ NOT to mobilization. Showing up costs the same whatever altitude you then
fly at; it is the area-proportional flying and processing that grows. Applying
it to the whole tariff would charge 21% more for the drive.
"""

#: The IEC TS 62446-3 conditions verification and conformance statement:
#: instrument identity and calibration traceability, plane-of-array readings
#: taken DURING the capture window, a signed conditions statement, and an
#: explicit non-conformance disclosure. Owner decision 2026-09-01.
#:
#: ⚠️ This is NOT a charge for measuring irradiance. We measure on every flight,
#: the pre-flight gate fails closed without it, and the marginal cost is 1.3-3.9%
#: of the minimum engagement — charging for that would be billing a customer for
#: our own compliance. What is sold is the DOCUMENT, which does not otherwise
#: exist, and only on work where a rejectable report is worthless.
_IEC_CONFORMANCE_PACKAGE = Decimal("450.00")


def commissioning_per_inspection_rate(mw: float) -> Decimal:
    """$/inspection for acceptance-grade (IEC 62446-1 / TS 62446-3) work.

    The standard inspection flown to IEC-grade GSD, plus the conformance
    package. Not a different product — a stricter capture and a document.

    🔴 `inspection_type = post_commissioning` has shipped end to end since the
    commissioning-acceptance arc — `tnv/wizard/commissioning_acceptance.py`
    gates on 600 W/m², writes a `[commissioning]` block and emits
    `commissioning.acceptance_started` / `.acceptance_signed_off` — and this
    module had NO line item for it. A shipped product with no price.

    Monotonic by construction, like `solar_per_inspection_rate`: a sum of
    non-negative terms in MW, so growth can never make the bill fall. That is
    the defect #603 removed from the solar curve and it must not re-enter here.
    """
    scaled = _SOLAR_MOBILIZATION + (
        solar_marginal_mw_charge(mw) * _IEC_GSD_FLIGHT_MULTIPLIER)
    return max(_SOLAR_MIN_PER_INSPECTION, scaled) + _IEC_CONFORMANCE_PACKAGE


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
    if inputs.service == "screening":
        # No platform subscription: there is no portal behind a screening
        # deliverable, and nothing recurs between scans.
        per_scan = screening_per_inspection_rate(inputs.mw)
        scans = Decimal(inputs.inspections_per_year) * per_scan
        return scans + travel_surcharge(inputs.travel_distance_miles)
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
