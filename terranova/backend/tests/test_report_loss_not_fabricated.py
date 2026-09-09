"""The inspection report must not invent a $0 annual loss.

`build_report_view_model` built each row as::

    annual_loss_usd = d.estimated_annual_loss_usd or 0.0

so a defect with no loss estimate became **zero at the row level**, and the
summed total could no longer tell:

* **no defects** — `$0` is TRUE, there is nothing to recover;
* **defects, none of them costed** — `$0` is FABRICATED.

Both printed a confident `$0` under *"Estimated annual production loss"*.

⚠️ This is #819's defect one layer earlier and in the document a customer
actually reads. The dashboard KPI is internal; the inspection report is the
deliverable.

⛔ THREE STATES, NOT TWO — the row count separates them. Returning `None`
whenever the sum is empty would over-correct and make a clean inspection look
unmeasured, which is the mistake #819 caught on the dashboard.

🔴 The group subtotals had the same trap. `sum(...)` over a list containing
`None` raises, and `sum(v or 0)` fabricates a zero — so `_sum_costed` is used
for the headline AND every subtotal, and a partially costed group cannot report
the costed part as though it were the whole.
"""

import pytest

from app.reporting.view_model import _sum_costed


# --------------------------------------------------------------------------
# The helper, which every total now goes through
# --------------------------------------------------------------------------

def test_all_costed_sums_normally():
    assert _sum_costed([100.0, 250.0]) == 350.0


def test_none_costed_is_none_not_zero():
    """🔴 THE DEFECT. `sum(v or 0)` would return 0.0 here and claim there is
    nothing to recover."""
    assert _sum_costed([None, None]) is None


def test_an_empty_input_is_none():
    """The caller decides what "no rows at all" means — for the headline that
    is 0.0, a fact. The helper does not guess it."""
    assert _sum_costed([]) is None


def test_a_partially_costed_group_sums_what_it_has():
    """⛔ AND IT DOES NOT RAISE. A bare `sum()` over a list containing None
    raises TypeError; that is what made the naive fix crash the report."""
    assert _sum_costed([100.0, None, 50.0]) == 150.0


def test_zero_is_a_value_not_an_absence():
    """A genuinely costed $0 finding must not be mistaken for an uncosted one:
    presence with a value, not truthiness — the same rule
    `assert_no_money_or_count` follows."""
    assert _sum_costed([0.0, 0.0]) == 0.0
    assert _sum_costed([0.0]) is not None


# --------------------------------------------------------------------------
# The row no longer coerces
# --------------------------------------------------------------------------

def test_the_row_keeps_a_null_loss_null():
    """`or 0.0` at the row level destroyed the distinction before the sum ever
    ran, so no downstream logic could recover it."""
    import inspect

    from app.reporting import view_model

    src = inspect.getsource(view_model.build_report_view_model)
    assert "annual_loss_usd=d.estimated_annual_loss_usd," in src, (
        "the row is coercing a NULL loss again")
    assert "estimated_annual_loss_usd or 0.0" not in src


def test_no_bare_sum_over_the_loss_field_remains():
    """⛔ THE REGRESSION GUARD. Any `sum(d.annual_loss_usd ...)` reintroduced
    later would raise on a NULL row — the crash that made the first version of
    this fix wrong."""
    import inspect

    from app.reporting import view_model

    src = inspect.getsource(view_model)
    assert "sum(d.annual_loss_usd" not in src


# --------------------------------------------------------------------------
# The template can render a null total
# --------------------------------------------------------------------------

def test_the_template_handles_a_null_total():
    """🔴 `None > float` RAISES. The year-on-year cell compared the total to
    the previous inspection, so a null total would have crashed the render
    rather than printing an em dash.
    """
    import pathlib

    tpl = (pathlib.Path(__file__).resolve().parents[1]
           / "app" / "reporting" / "templates" / "inspection_report.html"
           ).read_text(encoding="utf-8")
    assert "summary.total_annual_loss_usd is none" in tpl
    # The comparison must be guarded, not merely present.
    guard = tpl.index("summary.total_annual_loss_usd is none")
    compare = tpl.index("summary.total_annual_loss_usd >")
    assert guard < compare, (
        "the YoY comparison runs before the null check, so a null total "
        "raises instead of rendering")
