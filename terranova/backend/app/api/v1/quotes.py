"""Quote endpoints — sales-team-on-site quote workflow (Quote arc PR β.1).

POST  /api/v1/quotes        — staff: create quote (auto-computes tier_base)
GET   /api/v1/quotes        — staff: paginated list, optional ?status= filter
GET   /api/v1/quotes/{id}   — staff: single quote with line items
PATCH /api/v1/quotes/{id}   — staff: update status / line items / notes / total override

Cross-org by design (matches `/leads` pattern): quotes pre-date customer
Organization rows and span tenants. Gated on `require_staff` (Terranova
staff), NOT `require_role('admin')` — `admin` now means a customer's own
org admin, and gating on it would leak every tenant's quotes to any
customer admin. Documented as a multi-tenant N/A exemption in
`tests/test_multi_tenant_isolation.py::KNOWN_ISOLATION_COVERED`.

PDF render (`GET /api/v1/quotes/{id}/pdf`) ships in PR β.2.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, require_staff
from app.schemas.quote import (
    QuoteCreate,
    QuoteList,
    QuoteRead,
    QuoteUpdate,
)
from app.services import quote_pdf, quote_service


router = APIRouter(prefix="/quotes", tags=["quotes"])


@router.post("", response_model=QuoteRead, status_code=status.HTTP_201_CREATED)
async def create_quote_endpoint(
    payload: QuoteCreate,
    user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> QuoteRead:
    quote = await quote_service.create_quote(session, payload, created_by=user.id)
    return QuoteRead.model_validate(quote)


@router.get("", response_model=QuoteList)
async def list_quotes_endpoint(
    status_filter: str | None = Query(
        None,
        alias="status",
        description="Filter by status (draft / sent / accepted / declined / expired).",
    ),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    _user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> QuoteList:
    return await quote_service.list_quotes(
        session, status=status_filter, limit=limit, offset=offset
    )


@router.get("/{quote_id}", response_model=QuoteRead)
async def get_quote_endpoint(
    quote_id: int,
    _user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> QuoteRead:
    quote = await quote_service.get_quote(session, quote_id)
    if quote is None:
        raise HTTPException(status_code=404, detail="quote not found")
    return QuoteRead.model_validate(quote)


@router.patch("/{quote_id}", response_model=QuoteRead)
async def update_quote_endpoint(
    quote_id: int,
    payload: QuoteUpdate,
    _user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> QuoteRead:
    quote = await quote_service.update_quote(session, quote_id, payload)
    if quote is None:
        raise HTTPException(status_code=404, detail="quote not found")
    return QuoteRead.model_validate(quote)


@router.get("/{quote_id}/pdf")
async def get_quote_pdf_endpoint(
    quote_id: int,
    _user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Render + stream the quote as a PDF. Render-on-demand (no cache
    in v1) — every GET re-renders. ~1-2s per call for typical quotes."""
    quote = await quote_service.get_quote(session, quote_id)
    if quote is None:
        raise HTTPException(status_code=404, detail="quote not found")
    pdf_bytes = quote_pdf.render_quote_pdf(quote)
    filename = f"quote-{quote.created_at.year}-{quote.id:04d}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )
