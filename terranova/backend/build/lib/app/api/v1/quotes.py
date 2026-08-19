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
from app.middleware.auth import (
    CurrentUser, get_current_user, require_role, require_staff,
)
from app.schemas.quote import (
    QuoteAccept,
    QuoteCreate,
    QuoteList,
    QuotePricingPreview,
    QuotePricingPreviewRequest,
    QuoteRead,
    QuoteUpdate,
)
from app.services import org_access, pricing, quote_pdf, quote_service


router = APIRouter(prefix="/quotes", tags=["quotes"])


@router.post("", response_model=QuoteRead, status_code=status.HTTP_201_CREATED)
async def create_quote_endpoint(
    payload: QuoteCreate,
    user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> QuoteRead:
    quote = await quote_service.create_quote(session, payload, created_by=user.id)
    return QuoteRead.model_validate(quote)


# ⚠️ Declared BEFORE `/{quote_id}` on purpose. FastAPI matches in declaration
# order, so a later literal path would be swallowed by the parameterised route.
@router.post("/preview", response_model=QuotePricingPreview)
async def preview_quote_pricing_endpoint(
    payload: QuotePricingPreviewRequest,
    user: CurrentUser = Depends(require_staff),
) -> QuotePricingPreview:
    """Price a set of inputs without persisting anything.

    🔴 The quote form used to compute this in TypeScript from its own copy of
    the formulas, and that copy went stale when #603 repriced solar: a 250 MW
    quote displayed $1,200 against a backend that bills $17,050, and the form
    still carried the non-monotonic curve #603 had removed. See
    :class:`QuotePricingPreview` for the full account.

    Calls the SAME `pricing.compute_tier_base` that
    `quote_service.create_quote` calls, so the number the rep is shown and the
    number the quote is written with cannot drift apart. Takes no session — it
    touches no database and creates nothing.

    Staff-gated like the rest of this router: the pricing model is commercially
    sensitive and must not be probeable by customers.
    """
    return QuotePricingPreview(
        tier_base_amount_usd=pricing.compute_tier_base(payload.inputs),
    )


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


# ---- Customer-facing (org-scoped) — registered before /{quote_id} so the
# literal "mine" segment isn't parsed as an int quote id. ----


@router.get("/mine", response_model=QuoteList)
async def list_my_quotes(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> QuoteList:
    """Quotes attached to the customer's org (own subtree; all orgs for staff).
    Any org member can view; unattached quotes are never returned."""
    org_ids = await org_access.accessible_org_ids(session, user)
    return await quote_service.list_for_org(session, org_ids)


@router.get("/mine/{quote_id}", response_model=QuoteRead)
async def get_my_quote(
    quote_id: int,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> QuoteRead:
    org_ids = await org_access.accessible_org_ids(session, user)
    quote = await quote_service.get_for_org(session, org_ids, quote_id)
    if quote is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quote not found")
    return QuoteRead.model_validate(quote)


@router.post("/mine/{quote_id}/accept", response_model=QuoteRead)
async def accept_my_quote(
    quote_id: int,
    payload: QuoteAccept,
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> QuoteRead:
    """Customer accepts + e-signs their quote (org admin only). The quote must
    be attached to the caller's accessible org, in 'sent' status, and unexpired
    (404 / 409 otherwise). Records the typed signature + accepted_at/by."""
    org_ids = await org_access.accessible_org_ids(session, user)
    quote = await quote_service.accept_quote(
        session, org_ids, quote_id,
        accepted_by=user.id, signature_name=payload.signature_name,
    )
    return QuoteRead.model_validate(quote)


@router.get("/mine/{quote_id}/pdf")
async def get_my_quote_pdf(
    quote_id: int,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Render + stream the customer's own quote as a PDF. Org-scoped (404
    outside the caller's accessible tree). Any org member may download — a
    read/consume action. Render-on-demand, no cache (mirrors the staff route).
    Registered before /{quote_id} so 'mine' isn't parsed as an int id."""
    org_ids = await org_access.accessible_org_ids(session, user)
    quote = await quote_service.get_for_org(session, org_ids, quote_id)
    if quote is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quote not found")
    pdf_bytes = quote_pdf.render_quote_pdf(quote)
    filename = f"quote-{quote.created_at.year}-{quote.id:04d}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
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
