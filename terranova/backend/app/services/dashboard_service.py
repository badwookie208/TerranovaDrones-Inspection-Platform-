"""Portfolio dashboard aggregations — scoped to the caller's org subtree.

All queries join through Site.organization_id; the route layer passes the
accessible org set (own org + sub-orgs) via the authenticated user, so a
parent org's dashboard rolls up its sub-orgs while callers can't peek across
tenants (siblings excluded).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import and_, desc, func, nullslast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Defect,
    DefectStatus,
    Inspection,
    InspectionStatus,
    InspectionType,
    Report,
    Site,
)
from app.schemas.dashboard import (
    AcceptanceSummary,
    ActivityItem,
    PortfolioDashboard,
    SiteAttention,
)
from app.services.acceptance_service import (
    _ACTIONABLE_SEVERITY,
    _CRITICAL_SEVERITY,
    AcceptanceGrade,
    evaluate_acceptance,
)


_OPEN_STATUSES = (
    DefectStatus.NEW,
    DefectStatus.ACKNOWLEDGED,
    DefectStatus.WORK_ORDERED,
    DefectStatus.IN_PROGRESS,
)


async def build_portfolio(
    session: AsyncSession,
    org_ids: set[UUID],
    since: datetime | None,
) -> PortfolioDashboard:
    now = datetime.now(timezone.utc)
    since = since or (now - timedelta(days=7))
    thirty_days_ago = now - timedelta(days=30)

    # 1. Sites count
    total_sites = (
        await session.execute(
            select(func.count(Site.id)).where(Site.organization_id.in_(org_ids))
        )
    ).scalar_one()

    # 2. Total annual loss across open defects.
    #
    # 🔴 NO `coalesce(..., 0.0)`. It collapsed two states a customer must be
    # able to tell apart:
    #   (a) there are no open defects            -> $0 is TRUE
    #   (b) there are open defects, none of which carry a loss estimate
    #                                            -> $0 is FABRICATED
    # Both rendered "$0" on the portfolio card, and (b) is the failure path
    # producing the value that means "fine". A customer reading $0 on a site
    # with open defects concludes there is nothing to recover.
    #
    # SUM over zero rows is NULL in SQL, so dropping the coalesce is what
    # distinguishes them; `covered` then separates (a) from (b) and lets the
    # card say which it is.
    loss_row = (
        await session.execute(
            select(
                func.sum(Defect.estimated_annual_loss_usd),
                func.count(Defect.id),
                func.count(Defect.estimated_annual_loss_usd),
            )
            .select_from(Defect)
            .join(Inspection, Defect.inspection_id == Inspection.id)
            .join(Site, Inspection.site_id == Site.id)
            .where(
                Site.organization_id.in_(org_ids),
                Defect.status.in_(_OPEN_STATUSES),
                Defect.visible_to_customer.is_(True),
            )
        )
    ).one()
    # ⚠️ `count(column)` counts NON-NULL values; `count(id)` counts rows. The
    # difference between them is exactly "open defects with no loss estimate",
    # which is the quantity that was invisible.
    total_loss_sum, open_defects, defects_with_loss = loss_row
    # ⚠️ THREE STATES, NOT TWO. A first cut returned None whenever the SUM was
    # NULL, which over-corrected: an org with NO open defects genuinely has
    # nothing to recover, and $0 is the true answer there. SUM over zero rows
    # is also NULL, so the row count is what separates them. The existing
    # `test_portfolio_isolated_per_org` (0 sites -> expects 0) caught this.
    if open_defects == 0:
        total_loss = 0.0        # nothing open: $0 is a FACT
    elif defects_with_loss == 0:
        total_loss = None       # open defects, none costed: UNKNOWN, not $0
    else:
        total_loss = float(total_loss_sum)  # may cover only part of the open set

    # 3. Open critical defects (severity ≥ 4)
    open_critical = (
        await session.execute(
            select(func.count(Defect.id))
            .select_from(Defect)
            .join(Inspection, Defect.inspection_id == Inspection.id)
            .join(Site, Inspection.site_id == Site.id)
            .where(
                Site.organization_id.in_(org_ids),
                Defect.severity >= 4,
                Defect.status.in_(_OPEN_STATUSES),
                Defect.visible_to_customer.is_(True),
            )
        )
    ).scalar_one()

    # 4. Inspections processed in last 30 days
    inspections_30d = (
        await session.execute(
            select(func.count(Inspection.id))
            .select_from(Inspection)
            .join(Site, Inspection.site_id == Site.id)
            .where(
                Site.organization_id.in_(org_ids),
                Inspection.status == InspectionStatus.PROCESSED,
                Inspection.inspection_date >= thirty_days_ago,
            )
        )
    ).scalar_one()

    # 5. Per-site aggregates (Needs Attention)
    per_site_q = (
        select(
            Site.id.label("site_id"),
            Site.name.label("site_name"),
            Site.capacity_mw,
            # 🔴 NOT `coalesce(sum, 0.0)`. `estimated_annual_loss_usd` is
            # nullable, so the coalesce turned "these defects carry no cost
            # estimate" into "$0" — the fabrication #819 fixed on the KPI and
            # #824 fixed in the inspection report, on a third surface.
            #
            # ⛔ THREE STATES, SEPARATED BY THE COUNT. `count(<column>)` counts
            # NON-NULL values while `count(id)` counts rows; the difference
            # between them is the quantity that was invisible.
            func.sum(Defect.estimated_annual_loss_usd).label("annual_loss"),
            func.count(Defect.estimated_annual_loss_usd).label("costed_count"),
            func.count(Defect.id).label("open_count"),
            func.count(Defect.id)
            .filter(Defect.severity >= 4)
            .label("critical_count"),
            func.count(Defect.id)
            .filter(Defect.created_at >= since)
            .label("new_defects"),
            func.max(Inspection.inspection_date).label("last_inspection"),
        )
        .select_from(Site)
        .outerjoin(Inspection, Inspection.site_id == Site.id)
        .outerjoin(
            Defect,
            and_(
                Defect.inspection_id == Inspection.id,
                Defect.status.in_(_OPEN_STATUSES),
                # Customer-visibility gate (PR 5): hidden defects don't
                # contribute to per-site loss/critical/new counts.
                Defect.visible_to_customer.is_(True),
            ),
        )
        .where(Site.organization_id.in_(org_ids))
        .group_by(Site.id, Site.name, Site.capacity_mw)
        # 🔴 NULLS LAST. `annual_loss` is now nullable, and in PostgreSQL a
        # DESC sort puts NULLs FIRST — so an uncosted site would head the list
        # it was previously excluded from. Ordering is presentation; the
        # inclusion rule below is the thing that decides what is true.
        .order_by(desc("critical_count"), nullslast(desc("annual_loss")))
        .limit(50)
    )
    rows = (await session.execute(per_site_q)).all()
    needs_attention = [
        SiteAttention(
            site_id=r.site_id,
            site_name=r.site_name,
            capacity_mw=r.capacity_mw,
            new_defects_since=int(r.new_defects or 0),
            open_critical_count=int(r.critical_count or 0),
            # ⛔ THREE STATES. No open defects at all -> 0.0, a fact. Open
            # defects, none of them costed -> None, rendered as an em dash.
            # Some costed -> the sum of what is known.
            estimated_annual_loss_usd=(
                0.0 if int(r.open_count or 0) == 0
                else (float(r.annual_loss)
                      if int(r.costed_count or 0) > 0 else None)
            ),
            last_inspection_date=r.last_inspection,
        )
        for r in rows
        # 🔴 THE DEFECT. `open_critical_count` was SELECTed, returned to the
        # client, rendered in the row — and left out of the test that decides
        # whether the row exists at all. A site with twelve open critical
        # defects, none carrying a cost estimate and none created in the last
        # seven days, satisfied neither clause and vanished from "Needs
        # Attention" — under which the UI renders a green tick and the words
        # "All sites in good condition."
        #
        # Both of the old clauses fail EXACTLY when the data is thinnest: a
        # loss estimate is absent whenever the model could not cost the class,
        # and `new_defects` is measured over a SEVEN DAY window, so any site
        # not inspected this week scores zero on it. The failure path produced
        # the value that means "fine".
        if (r.critical_count or 0) > 0
        or (r.annual_loss or 0) > 0
        or (r.new_defects or 0) > 0
    ]

    # 6. Recent activity: union of three event sources, top 15 by timestamp
    insp_q = (
        select(
            Inspection.id,
            Inspection.inspection_date,
            Site.id.label("site_id"),
            Site.name.label("site_name"),
        )
        .select_from(Inspection)
        .join(Site, Inspection.site_id == Site.id)
        .where(
            Site.organization_id.in_(org_ids),
            Inspection.status == InspectionStatus.PROCESSED,
            Inspection.updated_at >= since,
        )
        .order_by(Inspection.updated_at.desc())
        .limit(20)
    )
    crit_q = (
        select(
            Defect.id,
            Defect.created_at,
            Defect.severity,
            Site.id.label("site_id"),
            Site.name.label("site_name"),
        )
        .select_from(Defect)
        .join(Inspection, Defect.inspection_id == Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(
            Site.organization_id.in_(org_ids),
            Defect.severity >= 4,
            Defect.created_at >= since,
            Defect.visible_to_customer.is_(True),
        )
        .order_by(Defect.created_at.desc())
        .limit(20)
    )
    rpt_q = (
        select(
            Report.id,
            Report.created_at,
            Report.version,
            Site.id.label("site_id"),
            Site.name.label("site_name"),
        )
        .select_from(Report)
        .join(Inspection, Report.inspection_id == Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(
            Site.organization_id.in_(org_ids),
            Report.created_at >= since,
        )
        .order_by(Report.created_at.desc())
        .limit(20)
    )

    insp_rows = (await session.execute(insp_q)).all()
    crit_rows = (await session.execute(crit_q)).all()
    rpt_rows = (await session.execute(rpt_q)).all()

    activity: list[ActivityItem] = []
    for r in insp_rows:
        activity.append(
            ActivityItem(
                kind="inspection_completed",
                timestamp=r.inspection_date,
                site_id=r.site_id,
                site_name=r.site_name,
                target_id=r.id,
                description="Inspection completed",
            )
        )
    for r in crit_rows:
        activity.append(
            ActivityItem(
                kind="critical_defect_detected",
                timestamp=r.created_at,
                site_id=r.site_id,
                site_name=r.site_name,
                target_id=r.id,
                description=f"Severity {r.severity} defect detected",
            )
        )
    for r in rpt_rows:
        activity.append(
            ActivityItem(
                kind="report_generated",
                timestamp=r.created_at,
                site_id=r.site_id,
                site_name=r.site_name,
                target_id=r.id,
                description=f"Report v{r.version} generated",
            )
        )

    activity.sort(key=lambda a: a.timestamp, reverse=True)
    activity = activity[:15]

    # 7. Commissioning (IEC 62446-1) acceptance rollup. ONE grouped query over
    # every POST_COMMISSIONING inspection in the org subtree — total / actionable
    # / critical visible-defect counts + site capacity — then grade each in
    # Python via the pure `evaluate_acceptance` (was an N+1 that ran
    # `compute_inspection_acceptance`, two counts, per inspection on this hot
    # portfolio request). The frontend hides the KPI when total == 0.
    _visible = Defect.visible_to_customer.is_(True)
    acc_rows = (
        await session.execute(
            select(
                Inspection.id,
                Site.capacity_mw,
                func.count(Defect.id).filter(_visible),
                func.count(Defect.id).filter(
                    and_(_visible, Defect.severity >= _ACTIONABLE_SEVERITY)
                ),
                func.count(Defect.id).filter(
                    and_(_visible, Defect.severity >= _CRITICAL_SEVERITY)
                ),
            )
            .select_from(Inspection)
            .join(Site, Inspection.site_id == Site.id)
            .outerjoin(Defect, Defect.inspection_id == Inspection.id)
            .where(
                Site.organization_id.in_(org_ids),
                Inspection.inspection_type
                == InspectionType.POST_COMMISSIONING.value,
            )
            .group_by(Inspection.id, Site.capacity_mw)
        )
    ).all()
    passed = conditional = failed = 0
    for _iid, capacity_mw, total, actionable, critical in acc_rows:
        grade = evaluate_acceptance(
            total_defects=int(total),
            actionable_defects=int(actionable),
            critical_defects=int(critical),
            capacity_mw=capacity_mw,
        ).grade
        if grade == AcceptanceGrade.PASS:
            passed += 1
        elif grade == AcceptanceGrade.CONDITIONAL:
            conditional += 1
        else:
            failed += 1
    acceptance = AcceptanceSummary(
        total=len(acc_rows),
        passed=passed,
        conditional=conditional,
        failed=failed,
    )

    return PortfolioDashboard(
        total_sites=int(total_sites),
        total_annual_loss_usd=total_loss,
        loss_estimate_defect_count=int(defects_with_loss),
        open_defect_count=int(open_defects),
        open_critical_defects=int(open_critical),
        inspections_last_30_days=int(inspections_30d),
        needs_attention=needs_attention,
        recent_activity=activity,
        acceptance=acceptance,
        since=since,
    )
