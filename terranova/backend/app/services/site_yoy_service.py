"""Per-site YoY trend aggregations.

Returns chronological per-inspection metrics + latest-vs-previous
delta for the customer's web UI. Mirrors the operator-side YoY arc
(`tnv/yoy/`, PRs #89-91 + #93) so the customer view tells the same
story as the operator PDF panel.

PROCESSED-only filter: draft/processing inspections have incomplete
defect data; including them would muddy the trend with phantom-zero
points.

Multi-tenant: org_id is a required positional kwarg, enforced at the
type level. Cross-org or missing-site requests return 404 (per the
multi-tenant info-theoretic isolation pattern from #159).
"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Defect, Inspection, InspectionStatus, Site
from app.schemas.site_yoy import SiteYoY, YoYDelta, YoYInspectionPoint


async def get_site_yoy(
    session: AsyncSession,
    organization_id: UUID,
    site_id: UUID,
) -> SiteYoY:
    site = (
        await session.execute(
            select(Site).where(
                Site.id == site_id,
                Site.organization_id == organization_id,
            )
        )
    ).scalar_one_or_none()
    if site is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Site not found")

    stmt = (
        select(
            Inspection.id.label("inspection_id"),
            Inspection.inspection_date.label("inspection_date"),
            Inspection.inspection_type.label("inspection_type"),
            func.count(Defect.id).label("defect_count"),
            func.count(Defect.id).filter(Defect.severity == 1).label("sev1"),
            func.count(Defect.id).filter(Defect.severity == 2).label("sev2"),
            func.count(Defect.id).filter(Defect.severity == 3).label("sev3"),
            func.count(Defect.id).filter(Defect.severity == 4).label("sev4"),
            func.count(Defect.id).filter(Defect.severity == 5).label("sev5"),
            func.coalesce(
                func.sum(Defect.estimated_annual_loss_usd), 0.0
            ).label("annual_loss"),
        )
        .select_from(Inspection)
        .outerjoin(
            Defect,
            and_(
                Defect.inspection_id == Inspection.id,
                # Customer-visibility gate (PR 5): YoY per-severity counts +
                # annual-loss exclude staff-hidden defects.
                Defect.visible_to_customer.is_(True),
            ),
        )
        .where(
            Inspection.site_id == site_id,
            Inspection.status == InspectionStatus.PROCESSED,
        )
        .group_by(Inspection.id, Inspection.inspection_date)
        .order_by(Inspection.inspection_date.asc())
    )
    rows = (await session.execute(stmt)).all()

    points = [
        YoYInspectionPoint(
            inspection_id=r.inspection_id,
            inspection_date=r.inspection_date,
            is_baseline=(r.inspection_type == "post_commissioning"),
            defect_count=int(r.defect_count or 0),
            critical_count=int((r.sev4 or 0) + (r.sev5 or 0)),
            estimated_annual_loss_usd=float(r.annual_loss or 0.0),
            severity_mix={
                1: int(r.sev1 or 0),
                2: int(r.sev2 or 0),
                3: int(r.sev3 or 0),
                4: int(r.sev4 or 0),
                5: int(r.sev5 or 0),
            },
        )
        for r in rows
    ]

    delta = _compute_delta(points) if len(points) >= 2 else None

    return SiteYoY(
        site_id=site.id,
        site_name=site.name,
        inspections=points,
        delta=delta,
    )


def _compute_delta(points: list[YoYInspectionPoint]) -> YoYDelta:
    """latest vs previous. Caller guarantees len(points) >= 2."""
    prev = points[-2]
    latest = points[-1]
    count_change = latest.defect_count - prev.defect_count
    loss_change = (
        latest.estimated_annual_loss_usd - prev.estimated_annual_loss_usd
    )
    crit_change = latest.critical_count - prev.critical_count
    count_pct = (
        (count_change / prev.defect_count) * 100.0
        if prev.defect_count > 0 else None
    )
    loss_pct = (
        (loss_change / prev.estimated_annual_loss_usd) * 100.0
        if prev.estimated_annual_loss_usd > 0 else None
    )
    return YoYDelta(
        defect_count_change=count_change,
        defect_count_pct_change=count_pct,
        estimated_annual_loss_change_usd=loss_change,
        estimated_annual_loss_pct_change=loss_pct,
        critical_count_change=crit_change,
    )
