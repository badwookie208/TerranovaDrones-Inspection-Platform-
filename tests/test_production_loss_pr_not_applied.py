"""The performance ratio must NOT be applied to the loss chain.

🔴 WHAT WENT WRONG (found by the derived-number audit, 2026-08-09). The loss
chain read::

    annual_loss_usd = kw_affected * specific_yield_kwh_per_kw
                    * performance_ratio * tariff_usd_per_kwh

``specific_yield_kwh_per_kw`` is DELIVERED energy per installed kW — PVsyst
reports it as ``E_Grid / Pnom``, and "actuals" is metered output. Both already
have the performance ratio inside them, so multiplying again discounted the same
physical losses twice and made **every dollar figure in every delivered report
~17% too low**.

⚠️ WHY IT SURVIVED REVIEW FOR SO LONG. Nothing about the expression looks wrong.
Both factors are real quantities with correct units, and the product has the
right units too — dimensional analysis cannot catch it, because a performance
ratio is dimensionless. Only the two factors' MEANINGS collide, and meaning does
not appear in the arithmetic. That is what makes it worth a dedicated test
rather than a comment: a reader who does not already know which family of yield
figure the configs carry cannot tell the two versions apart by looking.

The configs are the evidence. West Texas fixed-tilt POA is ~2,100 kWh/m2/yr, so a
PR-inclusive specific yield lands near ``2100 * 0.83 ~= 1743`` and a DC-ideal one
near ``2100``. Every site config on the platform carries ~1,820 — unambiguously
the first family.

⭐ THE INVARIANCE IS THE TEST. Asserting a particular dollar figure would pass
just as happily if someone reintroduced the multiply and updated the expected
number to match. Asserting that the outputs do not MOVE when the performance
ratio moves cannot be satisfied that way.
"""
from __future__ import annotations

import pytest

from tnv.classify import ClassifiedAnomaly
from tnv.production_loss import LossModel, annual_usd, compute_per_anomaly_loss, summarize

#: The real Permian configuration, so the numbers below are the ones customers see.
YIELD = 1820.0
TARIFF = 0.035


def _model(pr: float) -> LossModel:
    return LossModel(module_w_dc=400, specific_yield_kwh_per_kw=YIELD,
                     tariff_usd_per_kwh=TARIFF, performance_ratio=pr)


def _anom(idx: int, class_slug: str, severity: str, derate: float,
          n: int | None = None, n_max: int | None = None) -> ClassifiedAnomaly:
    return ClassifiedAnomaly(
        id=f"a{idx}", lat=32.11, lon=-102.55, delta_t_c=12.0,
        class_slug=class_slug, class_name=class_slug.replace("_", " ").title(),
        severity=severity, confidence=0.9, recommended_action="x",
        production_derate=derate, address="—",
        priority="P0" if severity == "High" else "P2", kw_affected=0.0,
        affected_module_count=n, affected_module_count_max=n_max,
    )


def _population() -> list[ClassifiedAnomaly]:
    """A mix that exercises every dollar output at once, including the bracket."""
    return [
        _anom(1, "module_outage", "High", 1.0, n=30, n_max=60),   # bracketed
        _anom(2, "bypass_diode", "Medium-High", 0.15),            # feeds p1_recoverable
        _anom(3, "single_cell_hotspot", "Medium", 0.03),
        _anom(4, "soiling", "Low", 0.02),
    ]


def _all_dollar_outputs(pr: float) -> dict:
    """Every customer-facing money figure the module can emit, at this PR."""
    anomalies = compute_per_anomaly_loss(_population(), _model(pr))
    s = summarize(anomalies, _model(pr))
    return {
        "per_anomaly": [a.annual_loss_usd for a in anomalies],
        "per_anomaly_max": [a.annual_loss_usd_max for a in anomalies],
        "by_class": {r["class_slug"]: r["annual_loss_usd"] for r in s["by_class"]},
        "total": s["annual_revenue_loss_usd"],
        "total_max": s["annual_revenue_loss_usd_max"],
        "p1_recoverable": s["p1_recoverable_annual_usd"],
        "headline": s["headline"],
    }


# --------------------------------------------------------------------------- #
# ⭐ The invariance                                                             #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("pr", [0.5, 0.83, 1.0, 2.0])
def test_no_dollar_figure_moves_when_the_performance_ratio_moves(pr):
    """⭐ THE POINT. Six call sites multiplied by the PR; if any one of them is
    ever restored, the figure it feeds diverges here.

    Includes ``headline``, because the total is interpolated into a customer-
    facing sentence — a fix applied to the fields but not the sentence would
    ship a report whose prose contradicted its own table.
    """
    assert _all_dollar_outputs(pr) == _all_dollar_outputs(0.83)


def test_the_invariance_is_not_vacuous():
    """🔴 GUARDS THE GUARD. If the population priced to $0 — every derate zero, or
    ``_anom`` silently failing to set a count — the assertion above would hold for
    any arithmetic at all, including the buggy version. So: the figures must be
    non-zero, and they must be figures the PR would visibly have moved.
    """
    out = _all_dollar_outputs(0.83)

    assert out["total"] > 0
    assert out["p1_recoverable"] > 0
    assert all(v > 0 for v in out["by_class"].values())
    assert any(v for v in out["per_anomaly_max"] if v)

    # The old expression at PR=0.5 would have produced a visibly different total.
    # If it would NOT have, this file proves nothing.
    assert out["total"] * 0.5 != pytest.approx(out["total"])


# --------------------------------------------------------------------------- #
# The arithmetic itself                                                         #
# --------------------------------------------------------------------------- #


def test_the_loss_chain_is_exactly_kw_times_yield_times_tariff():
    """No fourth factor, stated positively rather than by absence."""
    assert annual_usd(10.0, _model(0.83)) == pytest.approx(10.0 * YIELD * TARIFF)


def test_a_full_module_outage_prices_at_nameplate():
    """A 30-module outage at 400 W and 100% derate is 12 kW down, and 12 kW of
    delivered energy at the modeled tariff is $764/yr. Under the double-discount
    it read $634 — the shape of the shortfall in every report shipped to date.
    """
    model = _model(0.83)
    a = compute_per_anomaly_loss([_anom(1, "module_outage", "High", 1.0, n=30)], model)[0]

    assert a.kw_affected == pytest.approx(12.0)
    assert a.annual_loss_usd == pytest.approx(round(12.0 * YIELD * TARIFF, 0))
    assert a.annual_loss_usd > 700  # would be ~634 with the PR applied


def test_the_punch_list_and_the_headline_still_agree():
    """The two are computed by different routes — per-anomaly rounding vs
    unrounded kW — and collapsing six expressions into one must not have let
    them drift. Tolerance is the accumulated per-anomaly rounding, nothing more.
    """
    model = _model(0.83)
    anomalies = compute_per_anomaly_loss(_population(), model)
    s = summarize(anomalies, model)

    assert sum(a.annual_loss_usd for a in anomalies) == pytest.approx(
        s["annual_revenue_loss_usd"], abs=len(anomalies))


def test_a_range_still_cannot_run_backwards():
    """Regression pin carried over from the bracket work: the max is computed
    from kW by the same route as the low end, so it can never land below it."""
    model = _model(0.83)
    s = summarize(compute_per_anomaly_loss(_population(), model), model)

    assert s["annual_revenue_loss_usd_max"] >= s["annual_revenue_loss_usd"]
    assert s["has_loss_range"] is True
