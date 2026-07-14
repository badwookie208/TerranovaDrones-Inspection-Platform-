"""Documents-hub endpoint tests.

The feed is a derived union over reports / invoices / quotes / synthesized
punch-list rows (no `documents` table), org+site-scoped. Also covers the new
customer quote-PDF route added for the hub.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
import pytest_asyncio

from app.db.models import (
    Defect,
    DefectStatus,
    Inspection,
    InspectionStatus,
    Invoice,
    Quote,
    Report,
    Site,
    VerticalType,
)

NOW = datetime.now(timezone.utc)
T_REPORT = NOW - timedelta(days=1)   # newest
T_QUOTE = NOW - timedelta(days=2)
T_INVOICE = NOW - timedelta(days=3)
T_PUNCH = NOW - timedelta(days=4)    # oldest (inspection_date)


@pytest_asyncio.fixture
async def docs_world(db, seeded_org, seeded_defect_types):
    """One of each document type in the seeded org."""
    org, _admin, _viewer = seeded_org

    site = Site(
        organization_id=org.id,
        name="Docs Site",
        vertical=VerticalType.SOLAR,
        capacity_mw=50,
    )
    db.add(site)
    await db.flush()

    insp = Inspection(
        site_id=site.id,
        inspection_date=T_PUNCH,
        status=InspectionStatus.PROCESSED,
    )
    db.add(insp)
    await db.flush()

    # Report
    db.add(
        Report(
            inspection_id=insp.id,
            version=2,
            pdf_url="s3://demo/report.pdf",
            created_at=T_REPORT,
        )
    )
    # A customer-visible defect → the inspection has a punch list.
    db.add(
        Defect(
            inspection_id=insp.id,
            defect_type_id=seeded_defect_types["hotspot_multi"].id,
            severity=3,
            status=DefectStatus.NEW,
            affected_module_count=2,
            estimated_annual_loss_usd=400.0,
            visible_to_customer=True,
        )
    )
    # Invoice
    invoice = Invoice(
        organization_id=org.id,
        status="sent",
        amount_total_usd=Decimal("12500.00"),
        issued_at=T_INVOICE,
    )
    # Quote
    quote = Quote(
        organization_id=org.id,
        customer_name="Contact",
        customer_email="contact@customer.dev",
        customer_location="Midland, TX",
        vertical="solar",
        tier_base_amount_usd=Decimal("10000.00"),
        total_amount_usd=Decimal("11000.00"),
        status="sent",
        expires_at=NOW + timedelta(days=30),
        created_at=T_QUOTE,
    )
    db.add_all([invoice, quote])
    await db.commit()
    await db.refresh(invoice)
    await db.refresh(quote)
    return {"site": site, "inspection": insp, "invoice": invoice, "quote": quote}


async def test_lists_all_four_kinds_newest_first(client, admin_headers, docs_world):
    r = await client.get("/api/v1/documents", headers=admin_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 4
    kinds = [d["kind"] for d in body["items"]]
    # Newest-first: report (-1d), quote (-2d), invoice (-3d), punch_list (-4d).
    assert kinds == ["report", "quote", "invoice", "punch_list"]


async def test_list_documents_capped_to_most_recent(
    db, seeded_org, docs_world, monkeypatch
):
    # The hub stays bounded as documents accumulate — with the cap shrunk to 2,
    # only the two most-recent of the four seeded docs come back, newest-first.
    from app.services import document_service

    monkeypatch.setattr(document_service, "MAX_DOCUMENTS", 2)
    org, _, _ = seeded_org
    rows = await document_service.list_documents(db, {org.id}, None)
    assert len(rows) == 2
    assert [r.kind for r in rows] == ["report", "quote"]


async def test_download_urls_and_kinds(client, admin_headers, docs_world):
    items = (
        await client.get("/api/v1/documents", headers=admin_headers)
    ).json()["items"]
    by_kind = {d["kind"]: d for d in items}

    assert by_kind["report"]["download_kind"] == "object_url"
    assert by_kind["report"]["download_url"] == "s3://demo/report.pdf"
    assert by_kind["report"]["version"] == 2

    inv_id = docs_world["invoice"].id
    assert by_kind["invoice"]["download_kind"] == "api_pdf"
    assert by_kind["invoice"]["download_url"] == f"/api/v1/invoices/mine/{inv_id}/pdf"

    q_id = docs_world["quote"].id
    assert by_kind["quote"]["download_url"] == f"/api/v1/quotes/mine/{q_id}/pdf"

    insp_id = str(docs_world["inspection"].id)
    assert (
        by_kind["punch_list"]["download_url"]
        == f"/api/v1/inspections/{insp_id}/punch-list.pdf"
    )
    assert by_kind["punch_list"]["site_name"] == "Docs Site"


async def test_kind_filter(client, admin_headers, docs_world):
    body = (
        await client.get("/api/v1/documents?kind=invoice", headers=admin_headers)
    ).json()
    assert body["total"] == 1
    assert body["items"][0]["kind"] == "invoice"


async def test_punch_list_only_for_inspections_with_visible_defects(
    client, admin_headers, docs_world, db, seeded_org, seeded_defect_types
):
    """A second inspection whose only defect is staff-hidden must NOT synthesize
    a punch-list document."""
    org, _, _ = seeded_org
    site = docs_world["site"]
    insp2 = Inspection(
        site_id=site.id,
        inspection_date=NOW - timedelta(days=5),
        status=InspectionStatus.PROCESSED,
    )
    db.add(insp2)
    await db.flush()
    db.add(
        Defect(
            inspection_id=insp2.id,
            defect_type_id=seeded_defect_types["string_outage"].id,
            severity=5,
            status=DefectStatus.NEW,
            affected_module_count=9,
            estimated_annual_loss_usd=9000.0,
            visible_to_customer=False,  # hidden → no punch list
        )
    )
    await db.commit()

    items = (
        await client.get(
            "/api/v1/documents?kind=punch_list", headers=admin_headers
        )
    ).json()["items"]
    assert len(items) == 1  # still only the first inspection's punch list


async def test_isolated_per_org(client, docs_world, seeded_other_org, other_headers):
    body = (
        await client.get("/api/v1/documents", headers=other_headers)
    ).json()
    assert body["total"] == 0
    assert body["items"] == []


async def test_viewer_can_list_documents(client, viewer_headers, docs_world):
    """Documents are read/consume — a viewer (read-only for writes) may still
    list and download them."""
    r = await client.get("/api/v1/documents", headers=viewer_headers)
    assert r.status_code == 200
    assert r.json()["total"] == 4


async def test_customer_quote_pdf_cross_org_404(
    client, other_headers, docs_world, seeded_other_org
):
    """Cross-org download of the new /quotes/mine/{id}/pdf route is 404. Runs
    everywhere — the 404 fires (org-scope miss) before any PDF render, so no
    weasyprint needed."""
    q_id = docs_world["quote"].id
    cross = await client.get(
        f"/api/v1/quotes/mine/{q_id}/pdf", headers=other_headers
    )
    assert cross.status_code == 404


async def test_customer_can_download_own_quote_pdf(
    client, admin_headers, docs_world
):
    """Own-org quote download renders a PDF. Skipped where weasyprint (a heavy
    system-lib dep) isn't installed — e.g. the ubuntu backend CI shard; every
    other PDF-render path is likewise unexercised there."""
    pytest.importorskip("weasyprint")

    q_id = docs_world["quote"].id
    ok = await client.get(f"/api/v1/quotes/mine/{q_id}/pdf", headers=admin_headers)
    assert ok.status_code == 200, ok.text
    assert ok.headers["content-type"] == "application/pdf"
