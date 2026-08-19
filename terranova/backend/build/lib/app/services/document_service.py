"""Documents-hub aggregation.

Unions every downloadable customer PDF into one normalized, newest-first list:

  - report      one per Report row (join Inspection -> Site)
  - invoice     one per Invoice row (org-scoped)
  - quote       one per attached Quote row (org-scoped)
  - punch_list  SYNTHESIZED — one per inspection that has >=1 customer-visible
                defect (there is no punch-list document row; the PDF renders
                on demand from the defects)

Scoped by `accessible_org_ids` (all kinds) + `visible_site_ids` (reports /
punch lists — a field_tech only sees their assigned sites; None = no
restriction). No `documents` table — rows are assembled on read. See
docs/scoping/documents-hub-2026-07-12.md.
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Defect, Inspection, Invoice, Quote, Report, Site
from app.schemas.document import DocumentKind, DocumentRow
from app.services.invoice_service import _number as invoice_number


def _scope_sites(stmt: Select, visible_sites: set[UUID] | None) -> Select:
    """Apply the field_tech per-site restriction (None = no restriction)."""
    if visible_sites is not None:
        stmt = stmt.where(Site.id.in_(visible_sites))
    return stmt


# Cap each source query AND the merged result at the most-recent N, so the
# documents hub stays bounded as an account accumulates documents over its
# lifetime (the audit's readiness #5). The hub searches/filters client-side over
# this list, so this is a generous most-recent window, not user-facing pagination.
MAX_DOCUMENTS = 500


async def _report_rows(
    session: AsyncSession, org_ids: set[UUID], visible_sites: set[UUID] | None
) -> list[DocumentRow]:
    stmt = (
        select(
            Report.id,
            Report.version,
            Report.created_at,
            Report.pdf_url,
            Inspection.id.label("inspection_id"),
            Site.id.label("site_id"),
            Site.name.label("site_name"),
        )
        .join(Inspection, Report.inspection_id == Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(Site.organization_id.in_(org_ids))
    )
    rows = (
        await session.execute(
            _scope_sites(stmt, visible_sites)
            .order_by(Report.created_at.desc())
            .limit(MAX_DOCUMENTS)
        )
    ).all()
    return [
        DocumentRow(
            kind="report",
            title=f"Inspection report v{r.version}",
            date=r.created_at,
            site_id=r.site_id,
            site_name=r.site_name,
            inspection_id=r.inspection_id,
            version=r.version,
            # Stored object-store URL — frontend resolves via toPublicUrl.
            download_url=r.pdf_url,
            download_kind="object_url",
        )
        for r in rows
    ]


async def _punch_list_rows(
    session: AsyncSession, org_ids: set[UUID], visible_sites: set[UUID] | None
) -> list[DocumentRow]:
    # One row per inspection that has at least one customer-visible defect.
    stmt = (
        select(
            Inspection.id.label("inspection_id"),
            Inspection.inspection_date,
            Site.id.label("site_id"),
            Site.name.label("site_name"),
        )
        .join(Site, Inspection.site_id == Site.id)
        .join(Defect, Defect.inspection_id == Inspection.id)
        .where(
            Site.organization_id.in_(org_ids),
            Defect.visible_to_customer.is_(True),
        )
        .group_by(
            Inspection.id,
            Inspection.inspection_date,
            Site.id,
            Site.name,
        )
    )
    rows = (
        await session.execute(
            _scope_sites(stmt, visible_sites)
            .order_by(Inspection.inspection_date.desc())
            .limit(MAX_DOCUMENTS)
        )
    ).all()
    return [
        DocumentRow(
            kind="punch_list",
            title="EPC punch list",
            date=r.inspection_date,
            site_id=r.site_id,
            site_name=r.site_name,
            inspection_id=r.inspection_id,
            download_url=f"/api/v1/inspections/{r.inspection_id}/punch-list.pdf",
            download_kind="api_pdf",
        )
        for r in rows
    ]


async def _invoice_rows(
    session: AsyncSession, org_ids: set[UUID]
) -> list[DocumentRow]:
    rows = (
        await session.execute(
            select(Invoice)
            .where(Invoice.organization_id.in_(org_ids))
            .order_by(Invoice.created_at.desc())
            .limit(MAX_DOCUMENTS)
        )
    ).scalars().all()
    return [
        DocumentRow(
            kind="invoice",
            title=f"Invoice {invoice_number(inv.id)}",
            date=inv.issued_at or inv.created_at,
            status=inv.status,
            download_url=f"/api/v1/invoices/mine/{inv.id}/pdf",
            download_kind="api_pdf",
        )
        for inv in rows
    ]


async def _quote_rows(
    session: AsyncSession, org_ids: set[UUID]
) -> list[DocumentRow]:
    rows = (
        await session.execute(
            select(Quote)
            .where(Quote.organization_id.in_(org_ids))
            .order_by(Quote.created_at.desc())
            .limit(MAX_DOCUMENTS)
        )
    ).scalars().all()
    return [
        DocumentRow(
            kind="quote",
            title=f"Quote #{q.id}",
            date=q.created_at,
            status=q.status,
            download_url=f"/api/v1/quotes/mine/{q.id}/pdf",
            download_kind="api_pdf",
        )
        for q in rows
    ]


async def list_documents(
    session: AsyncSession,
    org_ids: set[UUID],
    visible_sites: set[UUID] | None,
    *,
    kind: DocumentKind | None = None,
) -> list[DocumentRow]:
    """The merged, newest-first document list, optionally filtered to one kind."""
    rows: list[DocumentRow] = []
    if kind in (None, "report"):
        rows += await _report_rows(session, org_ids, visible_sites)
    if kind in (None, "punch_list"):
        rows += await _punch_list_rows(session, org_ids, visible_sites)
    if kind in (None, "invoice"):
        rows += await _invoice_rows(session, org_ids)
    if kind in (None, "quote"):
        rows += await _quote_rows(session, org_ids)
    rows.sort(key=lambda d: d.date, reverse=True)
    return rows[:MAX_DOCUMENTS]
