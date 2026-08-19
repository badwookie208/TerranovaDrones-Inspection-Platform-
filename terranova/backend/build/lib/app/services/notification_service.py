"""Customer notifications feed — a derived, read-watermarked view.

The feed unions the same three event sources the dashboard "recent activity"
widget uses (app/services/dashboard_service.py), but org-scoped, paginated, and
annotated with per-item read state:

  - inspection_completed     Inspection flipped to PROCESSED (event time =
                             updated_at, i.e. when it became visible to the
                             customer — NOT the flight date, so a just-processed
                             inspection reads as unread even if flown days ago).
  - critical_defect_detected Defect severity >= 4, customer-visible (created_at).
  - report_generated         Report created (created_at).

There is no `notifications` table: items are computed on read from the
underlying rows, org-scoped by the caller's accessible_org_ids. "Unread" is a
single per-user watermark (`User.notifications_read_at`) — an item is unread
when its event timestamp is newer than the watermark; POST
/notifications/mark-read bumps the watermark to now().

See docs/scoping/customer-notifications-hub-2026-07-12.md.
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Defect,
    Inspection,
    InspectionStatus,
    Report,
    Site,
    User,
)
from app.schemas.notification import NotificationItem

# Only severity >= this is notification-worthy (matches the dashboard's
# "critical defect" threshold).
_CRITICAL_SEVERITY = 4


def _is_read(timestamp: datetime, read_at: datetime | None) -> bool:
    """An item is read when the user's watermark is at or after its event
    time. A NULL watermark (feed never opened) means nothing is read."""
    return read_at is not None and timestamp <= read_at


async def _inspection_items(
    session: AsyncSession, org_ids: Iterable[UUID], cap: int
) -> list[tuple[datetime, NotificationItem]]:
    rows = (
        await session.execute(
            select(
                Inspection.id,
                Inspection.updated_at,
                Site.id.label("site_id"),
                Site.name.label("site_name"),
            )
            .join(Site, Inspection.site_id == Site.id)
            .where(
                Site.organization_id.in_(org_ids),
                Inspection.status == InspectionStatus.PROCESSED,
            )
            .order_by(Inspection.updated_at.desc())
            .limit(cap)
        )
    ).all()
    return [
        (
            r.updated_at,
            NotificationItem(
                kind="inspection_completed",
                timestamp=r.updated_at,
                site_id=r.site_id,
                site_name=r.site_name,
                target_id=r.id,
                description="Inspection completed",
                read=False,  # filled in by build_feed once read_at is known
            ),
        )
        for r in rows
    ]


async def _critical_defect_items(
    session: AsyncSession, org_ids: Iterable[UUID], cap: int
) -> list[tuple[datetime, NotificationItem]]:
    rows = (
        await session.execute(
            select(
                Defect.id,
                Defect.created_at,
                Defect.severity,
                Site.id.label("site_id"),
                Site.name.label("site_name"),
            )
            .join(Inspection, Defect.inspection_id == Inspection.id)
            .join(Site, Inspection.site_id == Site.id)
            .where(
                Site.organization_id.in_(org_ids),
                Defect.severity >= _CRITICAL_SEVERITY,
                Defect.visible_to_customer.is_(True),
            )
            .order_by(Defect.created_at.desc())
            .limit(cap)
        )
    ).all()
    return [
        (
            r.created_at,
            NotificationItem(
                kind="critical_defect_detected",
                timestamp=r.created_at,
                site_id=r.site_id,
                site_name=r.site_name,
                target_id=r.id,
                description=f"Severity {r.severity} defect detected",
                read=False,
            ),
        )
        for r in rows
    ]


async def _report_items(
    session: AsyncSession, org_ids: Iterable[UUID], cap: int
) -> list[tuple[datetime, NotificationItem]]:
    rows = (
        await session.execute(
            select(
                Report.id,
                Report.created_at,
                Report.version,
                Site.id.label("site_id"),
                Site.name.label("site_name"),
            )
            .join(Inspection, Report.inspection_id == Inspection.id)
            .join(Site, Inspection.site_id == Site.id)
            .where(Site.organization_id.in_(org_ids))
            .order_by(Report.created_at.desc())
            .limit(cap)
        )
    ).all()
    return [
        (
            r.created_at,
            NotificationItem(
                kind="report_generated",
                timestamp=r.created_at,
                site_id=r.site_id,
                site_name=r.site_name,
                target_id=r.id,
                description=f"Report v{r.version} generated",
                read=False,
            ),
        )
        for r in rows
    ]


async def build_feed(
    session: AsyncSession,
    org_ids: set[UUID],
    *,
    read_at: datetime | None,
    limit: int,
    offset: int,
) -> list[NotificationItem]:
    """Return one page of the merged, newest-first notification feed.

    Each source is fetched newest-first up to `offset + limit` rows: the global
    top `offset + limit` items can never draw more than that many from any one
    source, so merging and slicing yields the correct page without a SQL UNION.
    """
    if not org_ids:
        return []
    cap = offset + limit
    if cap <= 0:
        return []
    per_source = (
        await _inspection_items(session, org_ids, cap)
        + await _critical_defect_items(session, org_ids, cap)
        + await _report_items(session, org_ids, cap)
    )
    per_source.sort(key=lambda pair: pair[0], reverse=True)
    page = per_source[offset : offset + limit]
    items: list[NotificationItem] = []
    for ts, item in page:
        item.read = _is_read(ts, read_at)
        items.append(item)
    return items


async def count_unread(
    session: AsyncSession,
    org_ids: set[UUID],
    *,
    read_at: datetime | None,
) -> int:
    """Count feed items newer than the read watermark across all sources.

    Three cheap COUNT queries rather than materializing the feed. A NULL
    watermark counts every item (the feed was never opened)."""
    if not org_ids:
        return 0

    insp_q = (
        select(func.count(Inspection.id))
        .join(Site, Inspection.site_id == Site.id)
        .where(
            Site.organization_id.in_(org_ids),
            Inspection.status == InspectionStatus.PROCESSED,
        )
    )
    crit_q = (
        select(func.count(Defect.id))
        .join(Inspection, Defect.inspection_id == Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(
            Site.organization_id.in_(org_ids),
            Defect.severity >= _CRITICAL_SEVERITY,
            Defect.visible_to_customer.is_(True),
        )
    )
    rpt_q = (
        select(func.count(Report.id))
        .join(Inspection, Report.inspection_id == Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(Site.organization_id.in_(org_ids))
    )
    if read_at is not None:
        insp_q = insp_q.where(Inspection.updated_at > read_at)
        crit_q = crit_q.where(Defect.created_at > read_at)
        rpt_q = rpt_q.where(Report.created_at > read_at)

    total = 0
    for q in (insp_q, crit_q, rpt_q):
        total += (await session.execute(q)).scalar_one()
    return int(total)


async def mark_all_read(session: AsyncSession, user_id: UUID) -> datetime:
    """Set the caller's watermark to now() and return it."""
    now = datetime.now(timezone.utc)
    user = (
        await session.execute(select(User).where(User.id == user_id))
    ).scalar_one()
    user.notifications_read_at = now
    await session.commit()
    return now
