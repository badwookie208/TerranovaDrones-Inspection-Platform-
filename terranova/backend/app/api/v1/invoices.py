"""Invoice endpoints — customer invoicing (org-hierarchy PR 7).

Staff (require_staff) raise + manage invoices across orgs; customers view
their own org's invoices. Customer routes (`/mine...`) are registered before
`/{invoice_id}` so the literal "mine" isn't parsed as an int id.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Organization
from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user, require_staff
from app.schemas.invoice import (
    InvoiceCreate,
    InvoiceList,
    InvoiceRead,
    InvoiceStatusUpdate,
)
from app.services import invoice_pdf, invoice_service, org_access

router = APIRouter(prefix="/invoices", tags=["invoices"])


# ---- Staff (cross-org) ----


@router.post("", response_model=InvoiceRead, status_code=status.HTTP_201_CREATED)
async def create_invoice_endpoint(
    payload: InvoiceCreate,
    user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> InvoiceRead:
    inv = await invoice_service.create_invoice(session, payload, created_by=user.id)
    return invoice_service._to_read(inv)


@router.post(
    "/from-quote/{quote_id}",
    response_model=InvoiceRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_from_quote_endpoint(
    quote_id: int,
    user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> InvoiceRead:
    """Generate an invoice from an accepted, org-attached quote (staff)."""
    inv = await invoice_service.create_from_quote(session, quote_id, created_by=user.id)
    return invoice_service._to_read(inv)


@router.get("", response_model=InvoiceList)
async def list_invoices_endpoint(
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    _user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> InvoiceList:
    return await invoice_service.list_all(
        session, status=status_filter, limit=limit, offset=offset
    )


# ---- Customer (org-scoped) — before /{invoice_id} ----


@router.get("/mine", response_model=InvoiceList)
async def list_my_invoices(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> InvoiceList:
    org_ids = await org_access.accessible_org_ids(session, user)
    return await invoice_service.list_for_org(session, org_ids)


@router.get("/mine/{invoice_id}", response_model=InvoiceRead)
async def get_my_invoice(
    invoice_id: int,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> InvoiceRead:
    org_ids = await org_access.accessible_org_ids(session, user)
    inv = await invoice_service.get_for_org(session, org_ids, invoice_id)
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    return invoice_service._to_read(inv)


@router.get("/mine/{invoice_id}/pdf")
async def get_my_invoice_pdf(
    invoice_id: int,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Render + stream the customer's invoice as a PDF. Org-scoped (404
    outside the caller's accessible tree). Render-on-demand, no cache."""
    org_ids = await org_access.accessible_org_ids(session, user)
    inv = await invoice_service.get_for_org(session, org_ids, invoice_id)
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    org_name = (
        await session.execute(
            select(Organization.name).where(Organization.id == inv.organization_id)
        )
    ).scalar_one_or_none() or "Customer"
    pdf_bytes = invoice_pdf.render_invoice_pdf(inv, bill_to=org_name)
    filename = f"invoice-INV-{inv.id:05d}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.patch("/{invoice_id}", response_model=InvoiceRead)
async def update_invoice_status_endpoint(
    invoice_id: int,
    payload: InvoiceStatusUpdate,
    _user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> InvoiceRead:
    """Staff status transition (sent / paid / void)."""
    inv = await invoice_service.set_status(session, invoice_id, payload.status)
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    return invoice_service._to_read(inv)
