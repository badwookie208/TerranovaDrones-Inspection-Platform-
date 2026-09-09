"""The published loss figure must be an estimate, not a floor wearing its label.

The report's headline KPI showed `annual_revenue_loss_usd` — the sum of count
FLOORS — under the label **"Est. annual revenue loss"**. A floor is not an
estimate. `affected_module_count` floors out for any fault larger than one
thermal frame footprint, so on exactly the classes worth the most money the
published number was a lower bound presented as a central one.

⭐ Measured against the platform's only electrical ground truth — block 072's
two operator-marked dead LBDs, confirmed open with a clamp meter at 0 A:

| LBD | floor | midpoint | max | MEASURED |
|---|---|---|---|---|
| 1 | 62 | 832 | 1,602 | **990** |
| 2 | 67 | 573 | 1,079 | **632** |

The floor is **6% and 11%** of truth. The midpoint is **84% and 91%**.

⚠️ **n = 2.** That is the only ground truth that exists, so the direction is
unambiguous and the magnitude is not well pinned — which is why the range stays
printed beside the estimate rather than being replaced by it.

On block 072 the delivered headline moves from `$5,392` to `~$16,000`
(range `$5,390–$26,700`).
"""

import pytest

from tnv.production_loss import central_estimate, round_significant


# --------------------------------------------------------------------------
# The ground truth this change rests on
# --------------------------------------------------------------------------

@pytest.mark.parametrize("floor,mx,truth", [(62, 1602, 990), (67, 1079, 632)])
def test_the_midpoint_is_closer_to_measured_truth_than_the_floor(
    floor, mx, truth,
):
    """⭐ THE WHOLE JUSTIFICATION, asserted rather than asserted-in-a-comment.

    If a future change to the bracket makes the floor the better estimate,
    this fails and the decision gets revisited — instead of the docstring
    quietly becoming wrong.
    """
    mid = central_estimate(floor, mx)
    assert abs(mid - truth) < abs(floor - truth), (
        "the floor is closer to truth than the midpoint for this LBD; the "
        "reason for publishing the midpoint no longer holds")


def test_the_floor_understates_truth_by_roughly_an_order_of_magnitude():
    """Pins the size of the problem, so "it was a bit low" cannot replace it
    in someone's memory."""
    for floor, truth in ((62, 990), (67, 632)):
        assert floor / truth < 0.15


# --------------------------------------------------------------------------
# central_estimate
# --------------------------------------------------------------------------

def test_a_bracket_yields_its_midpoint():
    assert central_estimate(62, 1602) == 832.0


def test_no_bracket_returns_the_value_unchanged():
    """⛔ THE CONTROL. When the count is exact — every single-module fault,
    which is most findings — there is nothing to average and the number must
    not move. Without this, "always midpoint" would silently rewrite figures
    that were already right."""
    assert central_estimate(500.0, None) == 500.0


def test_a_max_that_is_not_greater_than_the_floor_changes_nothing():
    """A degenerate bracket is not a bracket. Guards against a max that equals
    or undercuts the floor dragging the estimate down."""
    assert central_estimate(500.0, 500.0) == 500.0
    assert central_estimate(500.0, 400.0) == 500.0


def test_zero_stays_zero():
    """A site with no reportable findings must not acquire a loss figure."""
    assert central_estimate(0.0, None) == 0.0


# --------------------------------------------------------------------------
# round_significant — presentation only
# --------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    (18432.0, 18400.0),
    (5392.0, 5390.0),
    (26702.0, 26700.0),
    (87.4, 87.4),
    (0.0, 0.0),
])
def test_rounds_to_three_significant_figures(raw, expected):
    assert round_significant(raw) == expected


def test_rounding_never_invents_a_figure_from_nothing():
    assert round_significant(0.0) == 0.0
    assert round_significant(None or 0) == 0.0


def test_rounding_is_presentation_and_stays_out_of_the_arithmetic():
    """🔴 The unrounded values must remain in the summary so a downstream
    consumer can do its own maths without inheriting this decision. Rounding
    inside the model would compound across a sum.

    ⚠️ REWRITTEN 2026-09-09, AND IT IS NOW STRICTER, NOT LOOSER. This asserted
    ``"round_significant" not in getsource(summarize)`` -- a name check
    standing in for the real invariant. That proxy could not tell a rounded
    STORED FIELD (the thing that compounds) from a rounded number inside
    ``headline``, which is display prose and always was: it has carried
    ``f"${total_annual_usd:,.0f}"`` since it was written.

    The distinction started to matter when the headline was made to quote the
    same midpoint the cover KPI quotes. The KPI rounds; leaving the headline
    unrounded would have put "~$29,230" one line under "~$29,200" -- the exact
    disagreement that change exists to remove.

    So this now checks the FIELDS, which is what the docstring above always
    meant. A field that has been rounded to three significant figures fails
    here whatever it was rounded by.
    """
    from tnv.classify import ClassifiedAnomaly
    from tnv.production_loss import LossModel, summarize

    a = ClassifiedAnomaly(
        id="a1", lat=32.1, lon=-102.5, delta_t_c=25.0,
        class_slug="module_outage", class_name="Module outage",
        severity="High", recommended_action="Replace",
        confidence=0.9, production_derate=1.0, address=None,
    )
    # Chosen so the midpoint is 4 significant figures: rounding it to 3 would
    # move it, which is what makes this assertion able to fail at all.
    a.kw_affected, a.annual_loss_usd = 10.0, 1001.0
    a.kw_affected_max, a.annual_loss_usd_max = 40.0, 4007.0

    s = summarize([a], LossModel(module_w_dc=405.0,
                                 specific_yield_kwh_per_kw=1820.0,
                                 tariff_usd_per_kwh=0.035))

    from tnv.production_loss import central_estimate, round_significant

    # ⛔ THE CONTROL, derived from the BRACKET rather than from the stored
    # field. Asserting `mid != round_significant(mid)` alone would pass for the
    # wrong reason the moment the fixture stopped producing a value rounding
    # would move -- and it would keep passing silently.
    expected = round(central_estimate(s["annual_revenue_loss_usd"],
                                      s["annual_revenue_loss_usd_max"]), 0)
    assert round_significant(expected) != expected, (
        "the fixture no longer produces a midpoint that 3-sig-fig rounding "
        "would move, so this test cannot detect rounding in summarize()")

    assert s["annual_revenue_loss_usd_mid"] == expected, (
        "the stored midpoint is not the unrounded arithmetic; a downstream "
        "consumer summing these would inherit a presentation decision and "
        "compound it across the sum")


# --------------------------------------------------------------------------
# It reaches the summary, and the old fields are untouched
# --------------------------------------------------------------------------

def test_the_summary_carries_the_estimate_and_the_bracket():
    from tnv.production_loss import LossModel, summarize
    from tnv.classify import ClassifiedAnomaly

    a = ClassifiedAnomaly(
        id="a1", lat=32.1, lon=-102.5, delta_t_c=25.0,
        class_slug="module_outage", class_name="Module outage",
        severity="High", recommended_action="Replace",
        confidence=0.9, production_derate=1.0, address=None,
    )
    a.kw_affected, a.annual_loss_usd = 10.0, 1000.0
    a.kw_affected_max, a.annual_loss_usd_max = 40.0, 4000.0

    s = summarize([a], LossModel(module_w_dc=405.0,
                                 specific_yield_kwh_per_kw=1820.0,
                                 tariff_usd_per_kwh=0.035))
    assert "annual_revenue_loss_usd_mid" in s
    # ⛔ The pre-existing keys must be BYTE-IDENTICAL in meaning: every other
    # consumer (dashboard, CMMS, YoY, the cloud envelope) reads these and none
    # of them was asked to change.
    assert s["annual_revenue_loss_usd"] <= s["annual_revenue_loss_usd_mid"]
    assert s["annual_revenue_loss_usd_mid"] <= s["annual_revenue_loss_usd_max"]


def test_the_estimate_equals_the_floor_when_there_is_no_range():
    """A site whose faults all fit in one frame publishes exactly what it
    published before."""
    from tnv.production_loss import LossModel, summarize
    from tnv.classify import ClassifiedAnomaly

    a = ClassifiedAnomaly(
        id="a1", lat=32.1, lon=-102.5, delta_t_c=25.0,
        class_slug="multi_cell_hotspot", class_name="Multi-cell hotspot",
        severity="Medium", recommended_action="Replace",
        confidence=0.9, production_derate=0.1, address=None,
    )
    a.kw_affected, a.annual_loss_usd = 1.0, 100.0

    s = summarize([a], LossModel(module_w_dc=405.0,
                                 specific_yield_kwh_per_kw=1820.0,
                                 tariff_usd_per_kwh=0.035))
    assert s["has_loss_range"] is False
    assert s["annual_revenue_loss_usd_mid"] == s["annual_revenue_loss_usd"]
