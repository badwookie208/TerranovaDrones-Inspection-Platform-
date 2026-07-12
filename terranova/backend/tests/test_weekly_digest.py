"""Tests for the weekly digest stats + dispatcher."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest_asyncio

from app.db.models import (
    Defect,
    DefectStatus,
    Inspection,
    InspectionStatus,
    Report,
    Site,
    VerticalType,
)
from app.services.mailer import EmailPayload, Mailer
from app.services.weekly_digest import (
    compute_org_stats,
    render_digest_html,
    run_weekly_digest,
)


class RecorderMailer:
    def __init__(self) -> None:
        self.sent: list[EmailPayload] = []

    def send(self, payload: EmailPayload) -> None:
        self.sent.append(payload)


@pytest_asyncio.fixture
async def weekly_world(db, seeded_org, seeded_defect_types):
    org, admin, _ = seeded_org
    now = datetime.now(timezone.utc)

    site_a = Site(
        organization_id=org.id, name="Site A", vertical=VerticalType.SOLAR, capacity_mw=50
    )
    site_b = Site(
        organization_id=org.id, name="Site B", vertical=VerticalType.SOLAR, capacity_mw=25
    )
    db.add_all([site_a, site_b])
    await db.flush()

    insp_a = Inspection(
        site_id=site_a.id,
        inspection_date=now - timedelta(days=2),
        status=InspectionStatus.PROCESSED,
        updated_at=now - timedelta(days=2),
    )
    insp_b = Inspection(
        site_id=site_b.id,
        inspection_date=now - timedelta(days=3),
        status=InspectionStatus.PROCESSED,
        updated_at=now - timedelta(days=3),
    )
    # Older inspection — should NOT count
    insp_old = Inspection(
        site_id=site_a.id,
        inspection_date=now - timedelta(days=20),
        status=InspectionStatus.PROCESSED,
        updated_at=now - timedelta(days=20),
    )
    db.add_all([insp_a, insp_b, insp_old])
    await db.flush()

    dt = seeded_defect_types["hotspot_multi"]
    dt_low = seeded_defect_types["soiling"]

    db.add_all([
        # Within the 7-day window
        Defect(
            inspection_id=insp_a.id,
            defect_type_id=dt.id,
            severity=5,
            status=DefectStatus.NEW,
            affected_module_count=10,
            estimated_annual_loss_usd=5000.0,
            created_at=now - timedelta(days=2),
        ),
        Defect(
            inspection_id=insp_a.id,
            defect_type_id=dt.id,
            severity=3,
            status=DefectStatus.NEW,
            affected_module_count=2,
            estimated_annual_loss_usd=200.0,
            created_at=now - timedelta(days=2),
        ),
        Defect(
            inspection_id=insp_b.id,
            defect_type_id=dt_low.id,
            severity=2,
            status=DefectStatus.NEW,
            affected_module_count=4,
            estimated_annual_loss_usd=100.0,
            created_at=now - timedelta(days=3),
        ),
        # Outside the window — should NOT count
        Defect(
            inspection_id=insp_old.id,
            defect_type_id=dt.id,
            severity=5,
            status=DefectStatus.NEW,
            affected_module_count=10,
            estimated_annual_loss_usd=9999.0,
            created_at=now - timedelta(days=20),
        ),
    ])

    db.add(
        Report(
            inspection_id=insp_a.id,
            version=1,
            pdf_url="s3://demo/report.pdf",
            created_at=now - timedelta(days=2),
        )
    )
    await db.commit()
    return {"org": org, "admin": admin, "site_a": site_a, "site_b": site_b}


async def test_compute_org_stats_counts_only_within_window(db, weekly_world):
    org = weekly_world["org"]
    now = datetime.now(timezone.utc)
    stats = await compute_org_stats(
        db, org.id, window_start=now - timedelta(days=7), window_end=now
    )
    assert stats.new_defects == 3  # the 4th is outside window
    assert stats.new_critical == 1  # one sev-5
    assert stats.new_annual_loss_usd == 5300.0  # 5000 + 200 + 100
    assert stats.reports_generated == 1
    assert stats.inspections_completed == 2
    # last_seen tracking: none of the fixture users have last_seen_at set, so
    # active_users == 0 even though they exist.
    assert stats.active_users == 0


async def test_compute_org_stats_active_users_counts_recent_logins(db, weekly_world):
    """Set last_seen_at on the admin and confirm active_users picks it up."""
    admin = weekly_world["admin"]
    admin.last_seen_at = datetime.now(timezone.utc) - timedelta(days=1)
    await db.commit()

    org = weekly_world["org"]
    now = datetime.now(timezone.utc)
    stats = await compute_org_stats(
        db, org.id, window_start=now - timedelta(days=7), window_end=now
    )
    assert stats.active_users == 1
    # Top sites: Site A (5200) > Site B (100). Two entries.
    assert len(stats.top_sites) == 2
    assert stats.top_sites[0]["name"] == "Site A"
    assert stats.top_sites[0]["annual_loss_usd"] == 5200.0
    assert stats.top_sites[1]["name"] == "Site B"


async def test_render_digest_html_contains_expected_fields(db, weekly_world):
    org = weekly_world["org"]
    now = datetime.now(timezone.utc)
    stats = await compute_org_stats(
        db, org.id, window_start=now - timedelta(days=7), window_end=now
    )
    html = render_digest_html(
        stats=stats,
        greeting_name="Admin",
        window_start=now - timedelta(days=7),
        window_end=now,
        dashboard_url="http://example.com/dashboard",
    )
    assert "<!doctype html>" in html.lower()
    assert "Test Org" in html  # from seeded_org
    assert "Site A" in html
    assert "5,200" in html  # currency-formatted top site
    assert "Open dashboard" in html
    assert "http://example.com/dashboard" in html


async def test_run_weekly_digest_dispatches_to_admin(db, weekly_world):
    mailer = RecorderMailer()
    result = await run_weekly_digest(db, mailer=mailer)
    assert result.orgs_processed == 1
    assert result.emails_sent == 1  # one admin in seeded_org
    sent = mailer.sent[0]
    assert sent.subject.startswith("Terranova weekly digest")
    assert "@" in sent.to
    assert "Site A" in sent.html_body


async def test_run_weekly_digest_skips_opted_out_admin(db, weekly_world):
    """An admin who opted out of the digest gets no email, and the org is NOT
    miscounted as skipped-no-admins (it still has an admin)."""
    admin = weekly_world["admin"]
    admin.weekly_digest_opt_in = False
    await db.commit()

    mailer = RecorderMailer()
    result = await run_weekly_digest(db, mailer=mailer)
    assert result.orgs_processed == 1
    assert result.orgs_skipped_no_admins == 0  # org still has an admin
    assert result.emails_sent == 0  # the only admin opted out
    assert mailer.sent == []


async def test_run_weekly_digest_skips_org_with_no_admins(db):
    """Org with zero ADMIN users gets skipped (not blocking the dispatch)."""
    from app.db.models import Organization, User, UserRole

    no_admin_org = Organization(name="No Admin", slug="no-admin")
    db.add(no_admin_org)
    await db.flush()
    db.add(
        User(
            organization_id=no_admin_org.id,
            clerk_user_id="user_no_admin_viewer",
            email="viewer@noadmin.dev",
            full_name="Viewer Only",
            role=UserRole.VIEWER,
        )
    )
    await db.commit()

    mailer = RecorderMailer()
    result = await run_weekly_digest(db, mailer=mailer)
    assert result.orgs_skipped_no_admins == 1
    assert all("noadmin.dev" not in p.to for p in mailer.sent)
