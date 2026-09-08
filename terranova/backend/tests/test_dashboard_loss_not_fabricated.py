"""The portfolio card must not invent a $0 loss figure.

The KPI was `coalesce(sum(Defect.estimated_annual_loss_usd), 0.0)`, which
collapsed two states a customer must be able to tell apart:

* **no open defects** — `$0` is TRUE, there is nothing to recover;
* **open defects, none of which carry a loss estimate** — `$0` is FABRICATED.

Both rendered a confident **"$0"** on the "Annual loss exposure" card, and the
second is this platform's signature failure: the missing value produces the
number that means *fine*. A customer reading `$0` beside open defects concludes
there is nothing worth recovering.

⚠️ Not hypothetical. Every screening-sourced finding carries NULL financials by
construction — `tnv/screening.py::assert_no_money_or_count` raises if a row
carries `estimated_annual_loss_usd` at all — so a screening-only customer's
dashboard would read `$0` on every finding they were sent.

⛔ THERE ARE THREE STATES, NOT TWO. A first cut of this fix returned `None`
whenever the SUM was NULL, which over-corrected: `SUM` over zero rows is also
NULL, so an org with no defects would have read "unknown" when `$0` is the
honest answer. The pre-existing `test_portfolio_isolated_per_org` caught it.
"""

import pytest  # noqa: F401

# ⚠️ `dashboard_world` is defined in another TEST MODULE, not in conftest, so
# pytest cannot see it from here. Importing the fixture FUNCTION binds it as a
# module attribute, which is what registers it. Omitting this is how CI
# rejected #816 with `fixture 'solar_setup' not found`.
from tests.test_dashboard import dashboard_world  # noqa: F401


async def _portfolio(client, headers):
    r = await client.get("/api/v1/dashboard/portfolio", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------------------
# State 1: nothing open — $0 is a fact
# --------------------------------------------------------------------------

async def test_no_open_defects_reports_zero_not_null(
    client, seeded_other_org, other_headers,
):
    """⛔ THE CONTROL FOR THE OVER-CORRECTION. With nothing open there is
    genuinely nothing to recover, and `null` would be a worse answer than `0`:
    it would make a healthy portfolio look unmeasured."""
    body = await _portfolio(client, other_headers)
    assert body["total_annual_loss_usd"] == 0
    assert body["open_defect_count"] == 0
    assert body["loss_estimate_defect_count"] == 0


# --------------------------------------------------------------------------
# State 2: open defects, none costed — the fabrication
# --------------------------------------------------------------------------

async def test_open_defects_with_no_estimates_report_null_not_zero(
    client, admin_headers, dashboard_world, db,
):
    """🔴 THE DEFECT. Strip the loss estimates from every open defect and the
    card must stop claiming a number."""
    from sqlalchemy import update

    from app.db.models import Defect

    await db.execute(update(Defect).values(estimated_annual_loss_usd=None))
    await db.commit()

    body = await _portfolio(client, admin_headers)
    assert body["total_annual_loss_usd"] is None, (
        "a portfolio whose open defects carry no loss estimate reported a "
        "figure anyway: %r" % body["total_annual_loss_usd"])
    assert body["open_defect_count"] > 0, (
        "the fixture produced no open defects, so this test proves nothing")
    assert body["loss_estimate_defect_count"] == 0


async def test_the_null_is_distinguishable_from_the_zero(
    client, admin_headers, other_headers, seeded_other_org, dashboard_world, db,
):
    """⛔ THE WHOLE POINT, asserted directly: the two states must not render
    the same value. Either alone could pass while the bug remained.

    ⚠️ `seeded_other_org` is required even though it is unused in the body:
    `other_headers` only supplies a token, and without the fixture that user is
    not provisioned — the request 401s with "User not provisioned" rather than
    returning an empty portfolio. CI caught exactly that.
    """
    from sqlalchemy import update

    from app.db.models import Defect

    await db.execute(update(Defect).values(estimated_annual_loss_usd=None))
    await db.commit()

    with_defects = await _portfolio(client, admin_headers)
    without_defects = await _portfolio(client, other_headers)
    assert with_defects["total_annual_loss_usd"] is None
    assert without_defects["total_annual_loss_usd"] == 0
    assert with_defects["total_annual_loss_usd"] != \
        without_defects["total_annual_loss_usd"]


# --------------------------------------------------------------------------
# State 3: partly costed — a real number, plus its coverage
# --------------------------------------------------------------------------

async def test_a_real_total_is_still_reported(
    client, admin_headers, dashboard_world,
):
    """The control that the fix did not simply stop reporting. The existing
    suite pins the exact figure; this pins the type and the coverage fields."""
    body = await _portfolio(client, admin_headers)
    assert isinstance(body["total_annual_loss_usd"], (int, float))
    assert body["total_annual_loss_usd"] > 0
    assert body["loss_estimate_defect_count"] > 0


async def test_coverage_counts_expose_a_partial_total(
    client, admin_headers, dashboard_world, db,
):
    """🔴 THE SILENT CASE BETWEEN THE OTHER TWO. If SOME open defects are
    costed and others are not, the sum is real but covers only part of the
    portfolio — and a bare currency figure implies it covers all of it.

    `loss_estimate_defect_count < open_defect_count` is what lets the card say
    "N of M costed" instead of implying completeness.
    """
    from sqlalchemy import select, update

    from app.db.models import Defect

    ids = (await db.execute(select(Defect.id))).scalars().all()
    assert len(ids) >= 2, "fixture needs at least two defects for this case"
    await db.execute(
        update(Defect).where(Defect.id == ids[0])
        .values(estimated_annual_loss_usd=None))
    await db.commit()

    body = await _portfolio(client, admin_headers)
    assert body["total_annual_loss_usd"] is not None
    assert body["loss_estimate_defect_count"] < body["open_defect_count"], (
        "coverage counts cannot distinguish a partial total from a complete "
        "one: %r" % body)
