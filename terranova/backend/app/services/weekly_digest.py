"""Compute weekly stats per organization and render the digest email.

Per-org payload includes:
  - new_defects: defects with created_at in the window
  - new_critical: subset where severity >= 4
  - new_annual_loss_usd: sum of estimated_annual_loss_usd for those defects
  - reports_generated: Report rows in the window
  - inspections_completed: Inspection rows that flipped to PROCESSED in window
  - top_sites: 5 sites with the most new-loss exposure (label + $ amount)

Recipients: all users in the org with role ADMIN.

For each admin, the renderer produces a personalized HTML message. The
`Mailer` abstraction (LogMailer / SMTPMailer) handles delivery — set
`SMTP_HOST=` blank for dry runs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import (
    Defect,
    Inspection,
    InspectionStatus,
    Organization,
    Report,
    Site,
    User,
    UserRole,
)  # noqa: F401 — User used for active_users count below
from app.reporting.filters import JINJA_FILTERS
from app.services.mailer import EmailPayload, Mailer, make_mailer_from_settings

log = get_logger(__name__)


@dataclass
class OrgWeeklyStats:
    org_id: UUID
    org_name: str
    org_slug: str
    new_defects: int = 0
    new_critical: int = 0
    new_annual_loss_usd: float = 0.0
    reports_generated: int = 0
    inspections_completed: int = 0
    active_users: int = 0  # distinct users with last_seen_at in window
    top_sites: list[dict[str, Any]] = field(default_factory=list)


async def compute_org_stats(
    session: AsyncSession,
    org_id: UUID,
    window_start: datetime,
    window_end: datetime,
) -> OrgWeeklyStats:
    org = (
        await session.execute(select(Organization).where(Organization.id == org_id))
    ).scalar_one()

    base_defects = (
        select(Defect)
        .join(Inspection, Defect.inspection_id == Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(
            Site.organization_id == org_id,
            Defect.created_at >= window_start,
            Defect.created_at < window_end,
            # Customer-visibility gate (PR 5): the customer's weekly digest
            # counts + loss exclude staff-hidden defects.
            Defect.visible_to_customer.is_(True),
        )
    )

    new_defects = (
        await session.execute(select(func.count()).select_from(base_defects.subquery()))
    ).scalar_one()
    new_critical = (
        await session.execute(
            select(func.count()).select_from(
                base_defects.where(Defect.severity >= 4).subquery()
            )
        )
    ).scalar_one()
    new_loss = (
        await session.execute(
            select(func.coalesce(func.sum(Defect.estimated_annual_loss_usd), 0.0))
            .select_from(Defect)
            .join(Inspection, Defect.inspection_id == Inspection.id)
            .join(Site, Inspection.site_id == Site.id)
            .where(
                Site.organization_id == org_id,
                Defect.created_at >= window_start,
                Defect.created_at < window_end,
                Defect.visible_to_customer.is_(True),
            )
        )
    ).scalar_one()

    reports_generated = (
        await session.execute(
            select(func.count(Report.id))
            .join(Inspection, Report.inspection_id == Inspection.id)
            .join(Site, Inspection.site_id == Site.id)
            .where(
                Site.organization_id == org_id,
                Report.created_at >= window_start,
                Report.created_at < window_end,
            )
        )
    ).scalar_one()

    inspections_completed = (
        await session.execute(
            select(func.count(Inspection.id))
            .join(Site, Inspection.site_id == Site.id)
            .where(
                Site.organization_id == org_id,
                Inspection.status == InspectionStatus.PROCESSED,
                Inspection.updated_at >= window_start,
                Inspection.updated_at < window_end,
            )
        )
    ).scalar_one()

    active_users = (
        await session.execute(
            select(func.count(User.id)).where(
                User.organization_id == org_id,
                User.last_seen_at >= window_start,
                User.last_seen_at < window_end,
            )
        )
    ).scalar_one()

    top_sites_rows = (
        await session.execute(
            select(
                Site.name.label("name"),
                func.coalesce(func.sum(Defect.estimated_annual_loss_usd), 0.0).label(
                    "annual_loss_usd"
                ),
            )
            .join(Inspection, Inspection.site_id == Site.id)
            .join(Defect, Defect.inspection_id == Inspection.id)
            .where(
                Site.organization_id == org_id,
                Defect.created_at >= window_start,
                Defect.created_at < window_end,
                # Customer-visibility gate (PR 5): the top-sites loss ranking
                # in the customer digest excludes staff-hidden defects too.
                Defect.visible_to_customer.is_(True),
            )
            .group_by(Site.name)
            .order_by(func.sum(Defect.estimated_annual_loss_usd).desc())
            .limit(5)
        )
    ).all()
    top_sites = [
        {"name": r.name, "annual_loss_usd": float(r.annual_loss_usd or 0.0)}
        for r in top_sites_rows
        if (r.annual_loss_usd or 0.0) > 0
    ]

    return OrgWeeklyStats(
        org_id=org.id,
        org_name=org.name,
        org_slug=org.slug,
        new_defects=int(new_defects),
        new_critical=int(new_critical),
        new_annual_loss_usd=float(new_loss),
        reports_generated=int(reports_generated),
        inspections_completed=int(inspections_completed),
        active_users=int(active_users),
        top_sites=top_sites,
    )


def _jinja_env() -> Environment:
    templates_dir = Path(__file__).resolve().parent.parent / "reporting" / "templates"
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.filters.update(JINJA_FILTERS)
    return env


def render_digest_html(
    *,
    stats: OrgWeeklyStats,
    greeting_name: str,
    window_start: datetime,
    window_end: datetime,
    dashboard_url: str,
) -> str:
    env = _jinja_env()
    template = env.get_template("weekly_digest.html")
    return template.render(
        org_name=stats.org_name,
        org_slug=stats.org_slug,
        greeting_name=greeting_name,
        stats=stats,
        window_start=window_start,
        window_end=window_end,
        week_of=window_end.strftime("%b %d, %Y"),
        dashboard_url=dashboard_url,
    )


@dataclass
class DigestRunResult:
    orgs_processed: int = 0
    emails_sent: int = 0
    orgs_skipped_no_admins: int = 0


async def run_weekly_digest(
    session: AsyncSession,
    *,
    mailer: Mailer | None = None,
    window_end: datetime | None = None,
    window_days: int = 7,
) -> DigestRunResult:
    """For every org, compute stats and email admins."""
    settings = get_settings()
    mailer = mailer or make_mailer_from_settings(settings)
    if window_end is None:
        window_end = datetime.now(timezone.utc)
    window_start = window_end - timedelta(days=window_days)

    orgs = (
        (await session.execute(select(Organization))).scalars().all()
    )
    result = DigestRunResult()

    for org in orgs:
        result.orgs_processed += 1
        admins = (
            (
                await session.execute(
                    select(User).where(
                        User.organization_id == org.id,
                        User.role == UserRole.ADMIN,
                    )
                )
            )
            .scalars()
            .all()
        )
        if not admins:
            log.info("weekly_digest_skipped_no_admins", org_id=str(org.id))
            result.orgs_skipped_no_admins += 1
            continue

        stats = await compute_org_stats(session, org.id, window_start, window_end)
        for admin in admins:
            # Per-user opt-out: skip admins who turned the digest off in their
            # settings. The org's "has admins" check above is unaffected, so an
            # org isn't miscounted as skipped-no-admins just because its admins
            # opted out.
            if not admin.weekly_digest_opt_in:
                continue
            greeting = (admin.full_name or admin.email).split()[0]
            html = render_digest_html(
                stats=stats,
                greeting_name=greeting,
                window_start=window_start,
                window_end=window_end,
                dashboard_url=settings.digest_dashboard_url,
            )
            mailer.send(
                EmailPayload(
                    to=admin.email,
                    subject=f"Terranova weekly digest — {stats.org_name}",
                    html_body=html,
                )
            )
            result.emails_sent += 1

    log.info(
        "weekly_digest_complete",
        orgs=result.orgs_processed,
        emails=result.emails_sent,
        skipped=result.orgs_skipped_no_admins,
    )
    return result
