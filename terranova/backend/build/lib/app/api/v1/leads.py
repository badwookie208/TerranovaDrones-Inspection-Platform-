"""Lead intake endpoints — free-first-flight funnel (Move #2 PR β).

POST /api/v1/leads/free-flight-request — public, rate-limited per-IP.
GET  /api/v1/leads                     — admin-only, lists all leads.

Pre-customer surface: POST has no auth + no org context (leads exist
before any Organization row). GET is global-across-all-orgs because
the founder reviewing leads sees everyone's submission.

Multi-tenant isolation note: this endpoint legitimately bypasses the
per-org isolation pattern enforced everywhere else. Documented in
`tests/test_multi_tenant_isolation.py::KNOWN_ISOLATION_COVERED` as an
explicit exemption (along with the audit-log and users/me routes
which are also intentionally cross-org or self-only).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_db
from app.middleware.auth import CurrentUser, require_staff
from app.middleware.rate_limit import limiter
from app.schemas.lead import (
    LeadCreate,
    LeadCreateResponse,
    LeadList,
    LeadRead,
    LeadUpdate,
)
from app.services import lead_service


router = APIRouter(prefix="/leads", tags=["leads"])
_settings = get_settings()


@router.post(
    "/free-flight-request",
    response_model=LeadCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(_settings.rate_limit_lead_create)
async def submit_free_flight_request(
    request: Request,
    payload: LeadCreate,
    session: AsyncSession = Depends(get_db),
) -> LeadCreateResponse:
    await lead_service.create_lead(session, payload)
    return LeadCreateResponse(ok=True)


@router.get("", response_model=LeadList)
async def list_leads_staff(
    status_filter: str | None = Query(
        None,
        alias="status",
        description="Filter by lead status (e.g. 'new', 'contacted', 'qualified').",
    ),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    # Cross-org lead pipeline: Terranova staff only (leads span tenants and
    # predate customer orgs). NOT require_role('admin') — a customer's own
    # admin must not see other tenants' leads.
    _user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> LeadList:
    return await lead_service.list_leads(
        session, status=status_filter, limit=limit, offset=offset
    )


@router.patch("/{lead_id}", response_model=LeadRead)
async def triage_lead(
    payload: LeadUpdate,
    lead_id: int = Path(..., ge=1),
    # Staff-only, like GET: leads are the cross-tenant pipeline, so a customer's
    # own admin must never triage another tenant's lead.
    user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> LeadRead:
    return await lead_service.update_lead(
        session, lead_id, payload, reviewer_id=user.id
    )
