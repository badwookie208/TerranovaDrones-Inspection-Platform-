from __future__ import annotations

"""A fault bigger than one frame is priced as a RANGE, not a point estimate.

``affected_module_count`` is the most modules any SINGLE frame resolved. For a fault
that fits inside a 21 x 17 m frame that is an exact measurement. For a dead LBD —
~100 x 45 m, ~20 rows — it is a floor, and the loss model was multiplying it:

| marked fault | floor | TRUTH | area estimate |
|---|---|---|---|
| region 2 LBD | 62 | **~990** | 1,602 |
| region 1 LBD | 67 | **~632** | 1,079 |

So the most expensive class the platform detects was under-billed ~10-16x. The fix is
a bracket, not a bigger single number: the truth is known to lie between these on both
marked LBDs, and nothing measured says where.

🔑 The low end is unchanged everywhere, so every consumer that reads
``annual_loss_usd`` keeps reading exactly what it read before.
"""

import pytest

from tnv.classify import ClassifiedAnomaly
from tnv.production_loss import LossModel, compute_per_anomaly_loss, summarize

MODEL = LossModel(module_w_dc=400, specific_yield_kwh_per_kw=1820,
                  tariff_usd_per_kwh=0.035, performance_ratio=0.83)


def _anom(idx=1, *, count=62, count_max=None, derate=1.0, severity="High",
          class_slug="module_outage"):
    return ClassifiedAnomaly(
        id=f"a{idx}", lat=32.11, lon=-102.55, delta_t_c=5.3,
        class_slug=class_slug, class_name="Module outage", severity=severity,
        confidence=0.9, recommended_action="x", production_derate=derate,
        address="—", priority="P0",
        affected_module_count=count, affected_module_count_max=count_max,
    )


def test_a_fault_bigger_than_a_frame_is_priced_as_a_range():
    """Block 072's region 2 LBD: floor 62, area estimate 1,602."""
    a = compute_per_anomaly_loss([_anom(count=62, count_max=1602)], MODEL)[0]

    assert a.kw_affected == pytest.approx(24.8)          # 62 x 400 W
    assert a.kw_affected_max == pytest.approx(640.8)     # 1602 x 400 W
    assert a.annual_loss_usd_max > a.annual_loss_usd * 20
    # The truth (~990 modules) lies between what those two dollar figures bound.
    truth_usd = 990 * 0.4 * 1820 * 0.83 * 0.035
    assert a.annual_loss_usd < truth_usd < a.annual_loss_usd_max


def test_a_fault_inside_one_frame_keeps_a_single_number():
    """No max recorded => the frame contained the whole fault => no invented range."""
    a = compute_per_anomaly_loss([_anom(count=30, count_max=None)], MODEL)[0]

    assert a.kw_affected_max == 0.0
    assert a.annual_loss_usd_max == 0.0


def test_the_low_end_is_byte_for_byte_what_it_always_was():
    """🔴 The compatibility guarantee. Anything reading annual_loss_usd — the CMMS
    payload, the dashboard, the YoY delta — must see no change at all."""
    without = compute_per_anomaly_loss([_anom(count=62)], MODEL)[0]
    with_range = compute_per_anomaly_loss([_anom(count=62, count_max=1602)], MODEL)[0]

    assert with_range.kw_affected == without.kw_affected
    assert with_range.annual_loss_usd == without.annual_loss_usd


def test_a_max_below_the_floor_is_ignored_rather_than_inverting_the_range():
    """Defensive: a range that runs backwards would print '$900-$100'."""
    a = compute_per_anomaly_loss([_anom(count=100, count_max=40)], MODEL)[0]

    assert a.annual_loss_usd_max == 0.0


def test_summary_carries_both_ends_and_flags_that_a_range_exists():
    anoms = compute_per_anomaly_loss(
        [_anom(1, count=62, count_max=1602), _anom(2, count=30)], MODEL)
    s = summarize(anoms, MODEL)

    assert s["has_loss_range"] is True
    assert s["annual_revenue_loss_usd_max"] > s["annual_revenue_loss_usd"]
    # The low end still equals the sum of the low ends. Re-derived from the
    # literals rather than by calling annual_usd(), so the check stays
    # independent of the code it is checking — note there is deliberately no
    # performance-ratio factor here (the specific yield already carries it).
    assert s["annual_revenue_loss_usd"] == pytest.approx(
        round(s["affected_kw"] * 1820 * 0.035, 0), abs=2)


def test_the_site_total_range_never_runs_backwards():
    """🔴 Found by rendering a real report: the summary printed "$3,552-$3,549".

    The max was summed from per-anomaly dollar figures (each rounded), while the
    headline came from unrounded kW — so on a run with NO large fault the "max"
    landed below the headline. Both ends must come from the same arithmetic.
    """
    anoms = compute_per_anomaly_loss(
        [_anom(i, count=c) for i, c in enumerate([7, 13, 29, 3, 41], 1)], MODEL)
    s = summarize(anoms, MODEL)

    assert s["annual_revenue_loss_usd_max"] >= s["annual_revenue_loss_usd"]
    assert s["annual_revenue_loss_usd_max"] == s["annual_revenue_loss_usd"]


def test_a_run_with_no_large_faults_reports_no_range():
    """Every inspection before this change, and every one at a site whose faults fit
    in a frame, must look identical to before."""
    anoms = compute_per_anomaly_loss([_anom(1, count=30), _anom(2, count=12)], MODEL)
    s = summarize(anoms, MODEL)

    assert s["has_loss_range"] is False
    assert s["annual_revenue_loss_usd_max"] == s["annual_revenue_loss_usd"]
