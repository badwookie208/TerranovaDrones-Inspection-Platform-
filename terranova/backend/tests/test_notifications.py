"""Notifications feed endpoint tests.

The feed is derived (no `notifications` table) and read state is a single
per-user watermark (`User.notifications_read_at`). These tests pin down the
three event sources, newest-first ordering, the customer-visibility gate,
unread counting against the watermark, mark-read, pagination, and per-org
isolation.
"""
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

NOW = datetime.now(timezone.utc)
# Event timestamps, oldest -> newest.
T_REPORT = NOW - timedelta(days=8)
T_INSPECTION = NOW - timedelta(days=5)
T_DEFECT = NOW - timedelta(days=2)


@pytest_asyncio.fixture
async def notif_world(db, seeded_org, seeded_defect_types):
    """One site with exactly three feed-worthy events plus two that must be
    excluded (a non-critical defect and a staff-hidden critical defect)."""
    org, _admin, _viewer = seeded_org

    site = Site(
        organization_id=org.id,
        name="Notify Site",
        vertical=VerticalType.SOLAR,
        capacity_mw=100,
    )
    db.add(site)
    await db.flush()

    # Inspection: event time is updated_at (when it became PROCESSED/visible).
    insp = Inspection(
        site_id=site.id,
        inspection_date=NOW - timedelta(days=6),
        status=InspectionStatus.PROCESSED,
        updated_at=T_INSPECTION,
    )
    db.add(insp)
    await db.flush()

    dt_outage = seeded_defect_types["string_outage"]
    dt_soil = seeded_defect_types["soiling"]
    db.add_all([
        # Counts: critical + customer-visible.
        Defect(
            inspection_id=insp.id,
            defect_type_id=dt_outage.id,
            severity=5,
            status=DefectStatus.NEW,
            affected_module_count=10,
            estimated_annual_loss_usd=5000.0,
            visible_to_customer=True,
            created_at=T_DEFECT,
        ),
        # Excluded: below the critical threshold.
        Defect(
            inspection_id=insp.id,
            defect_type_id=dt_soil.id,
            severity=2,
            status=DefectStatus.NEW,
            affected_module_count=4,
            estimated_annual_loss_usd=80.0,
            visible_to_customer=True,
            created_at=T_DEFECT,
        ),
        # Excluded: critical but hidden from the customer.
        Defect(
            inspection_id=insp.id,
            defect_type_id=dt_outage.id,
            severity=5,
            status=DefectStatus.NEW,
            affected_module_count=7,
            estimated_annual_loss_usd=3000.0,
            visible_to_customer=False,
            created_at=T_DEFECT,
        ),
    ])
    db.add(
        Report(
            inspection_id=insp.id,
            version=1,
            pdf_url="s3://demo/report.pdf",
            created_at=T_REPORT,
        )
    )
    await db.commit()
    return {"org": org, "site": site, "inspection": insp}


async def _set_watermark(db, user, when: datetime | None) -> None:
    user.notifications_read_at = when
    await db.commit()


async def test_feed_lists_three_sources_newest_first(
    client, admin_headers, notif_world
):
    r = await client.get("/api/v1/notifications", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    kinds = [i["kind"] for i in body["items"]]
    # Exactly the three visible events (non-critical + hidden defects excluded).
    assert kinds == [
        "critical_defect_detected",  # -2d
        "inspection_completed",       # -5d
        "report_generated",           # -8d
    ]
    assert body["items"][0]["site_name"] == "Notify Site"


async def test_unread_count_all_when_never_read(
    client, admin_headers, notif_world
):
    r = await client.get("/api/v1/notifications", headers=admin_headers)
    body = r.json()
    # Watermark is NULL -> every item is unread.
    assert body["read_at"] is None
    assert body["unread_count"] == 3
    assert all(i["read"] is False for i in body["items"])


async def test_watermark_splits_read_and_unread(
    client, admin_headers, notif_world, seeded_org, db
):
    _org, admin, _viewer = seeded_org
    # Read up to 6 days ago: report (-8d) is read; inspection (-5d) and
    # defect (-2d) remain unread.
    await _set_watermark(db, admin, NOW - timedelta(days=6))

    r = await client.get("/api/v1/notifications", headers=admin_headers)
    body = r.json()
    assert body["unread_count"] == 2
    by_kind = {i["kind"]: i["read"] for i in body["items"]}
    assert by_kind["report_generated"] is True
    assert by_kind["inspection_completed"] is False
    assert by_kind["critical_defect_detected"] is False


async def test_mark_read_clears_unread(
    client, admin_headers, notif_world
):
    resp = await client.post(
        "/api/v1/notifications/mark-read", headers=admin_headers
    )
    assert resp.status_code == 200
    assert resp.json()["read_at"] is not None

    body = (
        await client.get("/api/v1/notifications", headers=admin_headers)
    ).json()
    assert body["unread_count"] == 0
    assert all(i["read"] is True for i in body["items"])
    assert body["read_at"] is not None


async def test_unread_count_endpoint_matches_feed(
    client, admin_headers, notif_world
):
    count = (
        await client.get(
            "/api/v1/notifications/unread-count", headers=admin_headers
        )
    ).json()["unread_count"]
    feed = (
        await client.get("/api/v1/notifications", headers=admin_headers)
    ).json()["unread_count"]
    assert count == feed == 3


async def test_pagination_slices_merged_feed(
    client, admin_headers, notif_world
):
    page1 = (
        await client.get(
            "/api/v1/notifications?limit=1&offset=0", headers=admin_headers
        )
    ).json()
    page2 = (
        await client.get(
            "/api/v1/notifications?limit=1&offset=1", headers=admin_headers
        )
    ).json()
    assert [i["kind"] for i in page1["items"]] == ["critical_defect_detected"]
    assert [i["kind"] for i in page2["items"]] == ["inspection_completed"]
    # unread_count is the global total, independent of the page window.
    assert page1["unread_count"] == 3
    assert page2["unread_count"] == 3


async def test_isolated_per_org(
    client, notif_world, seeded_other_org, other_headers
):
    # The other org has no sites -> empty feed, nothing unread.
    body = (
        await client.get("/api/v1/notifications", headers=other_headers)
    ).json()
    assert body["items"] == []
    assert body["unread_count"] == 0
