"""A site with open critical defects must never render as "in good condition".

`build_portfolio` selected `open_critical_count`, returned it, and the UI
rendered it in the row — and then left it out of the test that decides whether
the row exists at all::

    for r in rows
    if (r.annual_loss or 0) > 0 or (r.new_defects or 0) > 0

⛔ BOTH CLAUSES FAIL EXACTLY WHEN THE DATA IS THINNEST.
`estimated_annual_loss_usd` is nullable and is absent whenever the model could
not cost the class; `new_defects` is measured over a **seven day** window, so
any site not inspected this week scores zero on it. A site with twelve open
critical defects, none costed, last inspected three months ago, satisfied
neither clause and vanished from "Needs Attention" — under which the dashboard
renders a green tick and the words *"All sites in good condition."*

The failure path produced the value that means "fine".

🔴 AND THE LOSS WAS COALESCED. `func.coalesce(func.sum(...), 0.0)` turned "no
cost estimate" into "$0" on the row itself — #819's defect (the KPI) and
#824's (the inspection report) on a third surface. Three states now, separated
by `count(<column>)` (non-null values) against `count(id)` (rows):

* no open defects at all -> ``0.0``, a fact
* open defects, none costed -> ``None``, rendered as an em dash
* some costed -> the sum of what is known

⚠️ Ordering changed with it. Sorting purely by dollars would place every
newly-included uncosted site BELOW every costed one, where ``limit(50)``
truncates them first — the same invisibility by a different route. Open
criticals lead; loss orders within that, nulls last.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest_asyncio

from app.db.models import (
    Defect,
    DefectStatus,
    Inspection,
    InspectionStatus,
    Site,
    VerticalType,
)


@pytest_asyncio.fixture
async def uncosted_critical_world(db, seeded_org, seeded_defect_types):
    """One site that the old inclusion test made invisible.

    Every attribute is chosen to defeat one of the two old clauses:

    * ``estimated_annual_loss_usd=None`` — the class was never costed, so
      ``annual_loss`` sums to NULL and the ``> 0`` test is False.
    * ``created_at`` 60 days back — outside the seven-day ``since`` window, so
      ``new_defects`` is 0.

    What is left is three open defects, two of them critical.
    """
    org, _, _ = seeded_org
    now = datetime.now(timezone.utc)
    long_ago = now - timedelta(days=60)

    site = Site(
        organization_id=org.id,
        name="Site C (uncosted criticals)",
        vertical=VerticalType.SOLAR,
        capacity_mw=75,
    )
    db.add(site)
    await db.flush()
    site_id = site.id

    insp = Inspection(
        site_id=site_id,
        inspection_date=long_ago,
        status=InspectionStatus.PROCESSED,
    )
    db.add(insp)
    await db.flush()
    insp_id = insp.id

    dt_outage = seeded_defect_types["string_outage"]
    dt_multi = seeded_defect_types["hotspot_multi"]
    for sev, dt in ((5, dt_outage), (4, dt_multi), (2, dt_multi)):
        db.add(
            Defect(
                inspection_id=insp.id,
                defect_type_id=dt.id,
                severity=sev,
                status=DefectStatus.NEW,
                affected_module_count=6,
                # 🔴 THE FIELD THAT MADE THE SITE DISAPPEAR.
                estimated_annual_loss_usd=None,
                created_at=long_ago,
            )
        )
    await db.commit()
    # ⛔ PLAIN VALUES, captured before the objects expire. Reading an
    # attribute off a committed ORM instance triggers a lazy refresh, which on
    # an AsyncSession raises rather than quietly reloading.
    return SimpleNamespace(site_id=site_id, org_id=org.id, inspection_id=insp_id)


async def test_a_site_with_uncosted_criticals_is_not_hidden(
    client, admin_headers, uncosted_critical_world
):
    """🔴 THE DEFECT. Two open criticals, no cost estimate, nothing new this
    week — and the site was absent from the list entirely."""
    r = await client.get("/api/v1/dashboard/portfolio", headers=admin_headers)
    assert r.status_code == 200
    items = r.json()["needs_attention"]

    names = [i["site_name"] for i in items]
    assert any(n.startswith("Site C") for n in names), (
        "a site with 2 open critical defects is absent from Needs Attention, "
        "so the dashboard renders 'all clean' for it: %s" % names)


async def test_its_uncosted_loss_is_null_not_zero(
    client, admin_headers, uncosted_critical_world
):
    """⛔ `$0` beside a non-zero critical count is a fabrication. `None`
    renders as an em dash — `formatCurrency` already handles it."""
    r = await client.get("/api/v1/dashboard/portfolio", headers=admin_headers)
    row = next(i for i in r.json()["needs_attention"]
               if i["site_name"].startswith("Site C"))
    assert row["estimated_annual_loss_usd"] is None
    assert row["open_critical_count"] == 2


async def test_a_partially_costed_site_reports_what_it_has(
    client, admin_headers, db, uncosted_critical_world, seeded_defect_types
):
    """Some costed, some not: the sum of the known part, never zero, and never
    silently presented as the whole."""
    db.add(
        Defect(
            inspection_id=uncosted_critical_world.inspection_id,
            defect_type_id=seeded_defect_types["soiling"].id,
            severity=3,
            status=DefectStatus.NEW,
            affected_module_count=2,
            estimated_annual_loss_usd=250.0,
            created_at=datetime.now(timezone.utc) - timedelta(days=60),
        )
    )
    await db.commit()

    r = await client.get("/api/v1/dashboard/portfolio", headers=admin_headers)
    row = next(i for i in r.json()["needs_attention"]
               if i["site_name"].startswith("Site C"))
    assert row["estimated_annual_loss_usd"] == 250.0


async def test_a_genuinely_clean_site_is_still_excluded(
    client, admin_headers, db, seeded_org
):
    """⛔ THE CONTROL, AND THE OVER-CORRECTION GUARD.

    If the inclusion rule were loosened to "every site", the panel would list
    healthy sites and the fix would be worse than the defect: an operator who
    cannot tell which sites need attention is back where they started.

    A site with an inspection and NO open defects must stay out, and its loss
    must be a real ``0.0`` — nothing is open, so nothing is unknown.
    """
    org, _, _ = seeded_org
    site = Site(
        organization_id=org.id,
        name="Site D (genuinely clean)",
        vertical=VerticalType.SOLAR,
        capacity_mw=10,
    )
    db.add(site)
    await db.flush()
    db.add(
        Inspection(
            site_id=site.id,
            inspection_date=datetime.now(timezone.utc) - timedelta(days=3),
            status=InspectionStatus.PROCESSED,
        )
    )
    await db.commit()

    r = await client.get("/api/v1/dashboard/portfolio", headers=admin_headers)
    names = [i["site_name"] for i in r.json()["needs_attention"]]
    assert not any(n.startswith("Site D") for n in names), (
        "a site with no open defects is being listed as needing attention")


async def test_open_criticals_lead_the_ordering(
    client, admin_headers, db, uncosted_critical_world, seeded_defect_types
):
    """⚠️ `limit(50)` is why ordering is part of this fix and not a separate
    preference. Sorting purely by dollars puts every uncosted site below every
    costed one, and the truncation then hides exactly the rows this change
    exists to surface.
    """
    other = Site(
        organization_id=uncosted_critical_world.org_id,
        name="Site E (costed, no criticals)",
        vertical=VerticalType.SOLAR,
        capacity_mw=20,
    )
    db.add(other)
    await db.flush()
    insp = Inspection(
        site_id=other.id,
        inspection_date=datetime.now(timezone.utc) - timedelta(days=3),
        status=InspectionStatus.PROCESSED,
    )
    db.add(insp)
    await db.flush()
    db.add(
        Defect(
            inspection_id=insp.id,
            defect_type_id=seeded_defect_types["soiling"].id,
            severity=2,
            status=DefectStatus.NEW,
            affected_module_count=99,
            estimated_annual_loss_usd=999_999.0,
        )
    )
    await db.commit()

    r = await client.get("/api/v1/dashboard/portfolio", headers=admin_headers)
    names = [i["site_name"] for i in r.json()["needs_attention"]]
    c_at = next(i for i, n in enumerate(names) if n.startswith("Site C"))
    e_at = next(i for i, n in enumerate(names) if n.startswith("Site E"))
    assert c_at < e_at, (
        "a site with 2 open criticals and no cost estimate sorts below a site "
        "with zero criticals and a large one: %s" % names)


async def test_the_inclusion_rule_reads_the_critical_count():
    """⛔ Pins the mechanism, not only the outcome. The count was SELECTed and
    rendered for months while the filter beside it ignored it."""
    import inspect

    from app.services import dashboard_service

    src = inspect.getsource(dashboard_service.build_portfolio)
    assert 'if (r.critical_count or 0) > 0' in src, (
        "the Needs Attention filter no longer consults the open critical "
        "count")
    assert 'func.coalesce(\n                func.sum(Defect.estimated_annual_loss_usd), 0.0\n            )' not in src, (
        "the per-site loss is being coalesced to 0 again")
