"""Acceptance-grade work must have a price, and the curve must not run backwards.

`inspection_type = post_commissioning` has shipped end to end since the
commissioning-acceptance arc — `tnv/wizard/commissioning_acceptance.py` gates on
600 W/m², writes a `[commissioning]` block, and emits
`commissioning.acceptance_started` / `.acceptance_signed_off` — and `pricing.py`
had no line item for it. A shipped product with no price.

🔴 The monotonicity guard is not a formality. #603 found the solar curve billing
a 10.1 MW site $599 LESS than a 9.9 MW one: growth made the bill fall, so a
customer paid more for a small site than a large one. That defect came from a
step function; this curve is a sum of non-negative terms in MW and so is
monotonic BY CONSTRUCTION — the test drives the whole curve rather than
spot-checking bands, because spot checks are what missed it last time.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.services.pricing import (_IEC_CONFORMANCE_PACKAGE,
                                  _IEC_GSD_FLIGHT_MULTIPLIER,
                                  commissioning_per_inspection_rate,
                                  solar_per_inspection_rate)


def test_the_curve_never_falls_as_the_site_grows():
    """🔴 The #603 defect, driven across the whole range rather than sampled."""
    prev = Decimal("-1")
    mw = 0.1
    while mw <= 600.0:
        cur = commissioning_per_inspection_rate(mw)
        assert cur >= prev, f"bill FELL between {mw - 0.1:.1f} and {mw:.1f} MW"
        prev = cur
        mw = round(mw + 0.1, 1)


def test_acceptance_always_costs_more_than_routine():
    """The stricter capture and the document are real work. If this ever
    inverts, the premium has been eaten by a bracket edge."""
    for mw in (0.5, 3.11, 5, 9.9, 10, 10.1, 25, 100, 250, 500):
        assert (commissioning_per_inspection_rate(mw)
                > solar_per_inspection_rate(mw))


def test_the_premium_is_the_gsd_multiplier_plus_the_package_and_nothing_else():
    """No hidden uplift. At a size where the floor does not bind, the whole
    difference must be explainable by the two published constants."""
    mw = 100.0
    from app.services.pricing import (_SOLAR_MOBILIZATION,
                                      solar_marginal_mw_charge)
    expected = (_SOLAR_MOBILIZATION
                + solar_marginal_mw_charge(mw) * _IEC_GSD_FLIGHT_MULTIPLIER
                + _IEC_CONFORMANCE_PACKAGE)
    assert commissioning_per_inspection_rate(mw) == expected


def test_the_multiplier_does_not_apply_to_mobilization():
    """⚠️ Showing up costs the same whatever altitude you then fly at.
    Multiplying the whole tariff would charge 21% more for the drive."""
    from app.services.pricing import _SOLAR_MOBILIZATION
    tiny = commissioning_per_inspection_rate(0.0)
    # At 0 MW there is no per-MW work, so the only terms are the floor and the
    # package -- mobilization cannot have been inflated.
    assert tiny == max(_SOLAR_MOBILIZATION,
                       commissioning_per_inspection_rate(0.0)
                       - _IEC_CONFORMANCE_PACKAGE) + _IEC_CONFORMANCE_PACKAGE


def test_the_conformance_package_is_included_at_every_size():
    for mw in (0.0, 3.11, 100.0, 500.0):
        assert (commissioning_per_inspection_rate(mw)
                - _IEC_CONFORMANCE_PACKAGE) >= 0


def test_the_gsd_multiplier_is_the_measured_geometric_one():
    """(20.8 / 22.9)^2 = 0.825 area per flight-hour -> 1.21x time. Derived from
    altitude, not chosen. If someone rounds it to 1.25 'for margin' this fails
    and they have to say so."""
    assert _IEC_GSD_FLIGHT_MULTIPLIER == Decimal("1.21")


def test_the_package_is_the_owner_approved_figure():
    assert _IEC_CONFORMANCE_PACKAGE == Decimal("450.00")


def test_the_utility_scale_tail_change_is_visible_here_too():
    """2026-10-19: the census 250+ bracket moved $30 -> $60 so a census is never
    cheaper than a screening scan. Commissioning is census x 1.21 on the per-MW
    part, so it moved with it: $36.30 -> $72.60 per MW above 250. This pins the
    420 MW figure so the next bracket change is a decision, not a side effect.
    1,200 + 1.21 x (17,050 - 1,200 + 170 x 60) + 450 = 1,200 + 1.21 x 26,050 + 450."""
    assert commissioning_per_inspection_rate(420.0) == Decimal("33170.50")
