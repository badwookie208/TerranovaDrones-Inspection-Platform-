from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import (
    CurrentUser,
    get_current_user,
    require_role,
    require_role_or_service,
    require_staff_or_role,
)
from app.middleware.rate_limit import limiter, upload_limit
from app.schemas.common import Paginated
from app.schemas.defect import (
    SubstationDefectBatchIngest, SubstationDefectBatchResult,
)
from app.schemas.inspection_findings import (
    DetectionFindingsBatchIngest, DetectionFindingsBatchResult,
)
from app.schemas.inspection import (
    AcceptanceRead, InspectionCreate, InspectionRead, InspectionResolveRequest,
    InspectionResolveResult, InspectionUpdate,
)
from app.schemas.managed_flight import (
    ManagedFlightRequestCreate, ManagedFlightRequestDetail, ManagedFlightRequestRead,
)
from app.services import (
    acceptance_service, defect_service, inspection_service, managed_flight_service,
    org_access, punch_list_pdf, punch_list_service, site_access,
)

router = APIRouter(prefix="/inspections", tags=["inspections"])


@router.get("", response_model=Paginated[InspectionRead])
async def list_inspections(
    site_id: UUID | None = Query(None),
    status_: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Paginated[InspectionRead]:
    visible = await site_access.visible_site_ids(session, user)
    org_ids = await org_access.accessible_org_ids(session, user)
    items, total = await inspection_service.list_for_org(
        session, org_ids, site_id, status_, page, page_size,
        visible_sites=visible,
    )
    return Paginated(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=InspectionRead, status_code=status.HTTP_201_CREATED)
async def create_inspection(
    payload: InspectionCreate,
    # Data write: admin/analyst or staff (viewers read-only). Bulk ingestion
    # writes directly via the pipeline, not this endpoint.
    user: CurrentUser = Depends(require_staff_or_role("admin", "analyst")),
    session: AsyncSession = Depends(get_db),
) -> InspectionRead:
    return await inspection_service.create(session, user.organization_id, payload)


@router.post("/resolve", response_model=InspectionResolveResult)
async def resolve_inspection(
    payload: InspectionResolveRequest,
    # ADR-0033 PR-4b: the edge->cloud inspection handshake. Same
    # human-or-service auth as the PR-4a ingest routes
    # (`require_role_or_service`) — but unlike those routes there is no
    # `inspection_id` in the URL to resolve org from (creating it is the
    # whole point), so a service caller's org comes from the *site*
    # instead (`inspection_service.resolve_org_for_site`), never from the
    # caller. See `inspection_service.resolve_or_create` for the
    # race-safe create-or-get + tenant-isolation detail.
    principal: CurrentUser | None = Depends(
        require_role_or_service("admin", "analyst")
    ),
    session: AsyncSession = Depends(get_db),
) -> InspectionResolveResult:
    """Idempotently create-or-return the cloud `Inspection` keyed on
    `(site_id, external_ref)` (`external_ref` = the edge's stable mission
    id, `site.toml [detect].mission_id`).

    Called by `tnv.delivery.ship` before the cloud-publish step whenever
    `site.toml [cloud].inspection_id` isn't cached yet — this is what lets
    the edge auto-resolve the id instead of an operator hand-populating
    it. The resolved id is cached back into `site.toml` by the edge, so a
    given mission only calls this endpoint once in the common case; a
    re-run (retry, a second operator, a crashed prior run) always resolves
    back to the same row via the DB unique constraint, never a duplicate.
    """
    org_id = (
        principal.organization_id
        if principal is not None
        else await inspection_service.resolve_org_for_site(session, payload.site_id)
    )
    insp, created = await inspection_service.resolve_or_create(session, org_id, payload)
    return InspectionResolveResult(id=insp.id, created=created)


@router.get("/{inspection_id}", response_model=InspectionRead)
async def get_inspection(
    inspection_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> InspectionRead:
    visible = await site_access.visible_site_ids(session, user)
    org_ids = await org_access.accessible_org_ids(session, user)
    return await inspection_service.get(
        session, org_ids, inspection_id, visible_sites=visible
    )


@router.get("/{inspection_id}/acceptance", response_model=AcceptanceRead)
async def get_inspection_acceptance(
    inspection_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> AcceptanceRead:
    """IEC 62446-1 acceptance grade for an inspection (used by the frontend to
    show pass/conditional/fail on post-commissioning inspections). Org-scoped;
    404 if the inspection isn't in the caller's org."""
    visible = await site_access.visible_site_ids(session, user)
    org_ids = await org_access.accessible_org_ids(session, user)
    result = await acceptance_service.compute_inspection_acceptance(
        session, org_ids=org_ids, inspection_id=inspection_id,
        visible_sites=visible,
    )
    return AcceptanceRead(**result.to_dict())


@router.get("/{inspection_id}/punch-list.csv")
async def download_punch_list_csv(
    inspection_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Download the EPC punch-list (per-defect remediation list) as CSV.
    Org-scoped; 404 if the inspection isn't in the caller's org."""
    visible = await site_access.visible_site_ids(session, user)
    org_ids = await org_access.accessible_org_ids(session, user)
    csv_text, filename = await punch_list_service.build_punch_list_csv(
        session, org_ids=org_ids, inspection_id=inspection_id,
        visible_sites=visible, user_role=user.role,
    )
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{inspection_id}/punch-list.pdf")
async def download_punch_list_pdf(
    inspection_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Download the branded EPC punch-list as PDF. Org-scoped (404 cross-org)."""
    visible = await site_access.visible_site_ids(session, user)
    org_ids = await org_access.accessible_org_ids(session, user)
    try:
        pdf_bytes, filename = await punch_list_pdf.build_and_render_pdf(
            session, org_ids=org_ids, inspection_id=inspection_id,
            visible_sites=visible, user_role=user.role,
        )
    except punch_list_pdf.PunchListTooLargeForPdf as exc:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            detail=(
                f"This punch list has {exc.count} defects — too large to render as "
                "a PDF. Download the CSV export (punch-list.csv) instead; it is the "
                "complete per-defect list."
            ),
        ) from exc
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.patch("/{inspection_id}", response_model=InspectionRead)
async def update_inspection(
    inspection_id: UUID,
    payload: InspectionUpdate,
    # Data write: admin/analyst or staff (viewers read-only).
    user: CurrentUser = Depends(require_staff_or_role("admin", "analyst")),
    session: AsyncSession = Depends(get_db),
) -> InspectionRead:
    return await inspection_service.update(
        session, user.organization_id, inspection_id, payload
    )


@router.delete("/{inspection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_inspection(
    inspection_id: UUID,
    # Destructive: admin or staff only.
    user: CurrentUser = Depends(require_staff_or_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> None:
    await inspection_service.delete(session, user.organization_id, inspection_id)


@router.post(
    "/{inspection_id}/substation-defects",
    response_model=SubstationDefectBatchResult,
    status_code=status.HTTP_201_CREATED,
)
async def ingest_substation_defects(
    inspection_id: UUID,
    payload: SubstationDefectBatchIngest,
    principal: CurrentUser | None = Depends(
        require_role_or_service("admin", "analyst")
    ),
    session: AsyncSession = Depends(get_db),
) -> SubstationDefectBatchResult:
    """Batch-ingest operator-side `SubstationDetection` records as Defects.

    Called by `tnv.delivery` once per inspection. Idempotent via
    `(inspection_id, source_detection_id)` unique constraint. Per-row
    errors are collected and returned alongside the inserted count;
    a bad row doesn't abort the batch.

    Restricted to `admin` + `analyst` roles for a human caller — viewers +
    field_techs may not ingest findings on this endpoint. (A field_tech
    CAN close out a defect via PATCH /defects/{id} on an assigned site;
    "read-only on defects" is no longer true platform-wide.) The operator-side `tnv` CLI uses
    a dev-bearer or admin Clerk token, **or** (ADR-0033 PR-4a) a platform
    edge-ingest HMAC signature (`require_role_or_service`) — a service
    call carries no user row, so the target org is resolved from
    `inspection_id` itself (`defect_service.resolve_org_for_inspection`),
    not from the caller.
    """
    org_id = (
        principal.organization_id
        if principal is not None
        else await defect_service.resolve_org_for_inspection(session, inspection_id)
    )
    return await defect_service.batch_ingest_substation_defects(
        session, org_id, inspection_id, payload,
    )


@router.post(
    "/{inspection_id}/detection-findings",
    response_model=DetectionFindingsBatchResult,
    status_code=status.HTTP_201_CREATED,
)
async def ingest_detection_findings(
    inspection_id: UUID,
    payload: DetectionFindingsBatchIngest,
    principal: CurrentUser | None = Depends(
        require_role_or_service("admin", "analyst")
    ),
    session: AsyncSession = Depends(get_db),
) -> DetectionFindingsBatchResult:
    """Cloud receiver for the edge->cloud detection-ingest contract (ADR-0033).

    Called by `tnv.delivery` once per inspection, once findings are
    classified + clustered + costed on the edge. Idempotent via
    `(inspection_id, source_detection_id)` unique constraint. Per-row
    errors are collected and returned alongside the inserted count; a bad
    row doesn't abort the batch.

    **Publishability is a hard gate** (ADR-0033 decision 3): if the envelope
    is marked unpublishable, or any finding's `model_version` fails the
    independent server-side `-prod` re-check, the whole batch is refused
    with HTTP 422 and nothing is inserted — a non-`-prod` run must never
    populate a customer-visible dashboard.

    Vertical-generic by name (serves solar today; substation can migrate to
    this endpoint later per ADR-0033 decision 2 — it currently has its own
    receiver, `POST /{inspection_id}/substation-defects`, above).

    **Auth (ADR-0033 PR-4a)**: `admin` + `analyst` roles for a human
    Bearer-token caller — viewers + field_techs may not ingest findings
    here (a field_tech may still close one out via PATCH /defects/{id}).
    **Or** a platform edge-ingest HMAC signature
    (`app.middleware.auth.require_role_or_service`,
    `X-Terranova-Signature: sha256=<hex>` verified against
    `settings.edge_ingest_shared_secret`) — the credential
    `tnv.delivery.saas`'s sender already computes via
    `tnv.delivery.cmms.post_to_webhook`. A service call carries no user
    row, so the target org is resolved from `inspection_id` itself
    (`defect_service.resolve_org_for_inspection`), never from the caller —
    tenant isolation is preserved because the write always lands under the
    org the *URL's* inspection actually belongs to, not a caller-asserted
    org.
    """
    org_id = (
        principal.organization_id
        if principal is not None
        else await defect_service.resolve_org_for_inspection(session, inspection_id)
    )
    return await defect_service.batch_ingest_detection_findings(
        session, org_id, inspection_id, payload,
    )


@router.post(
    "/{inspection_id}/managed-flight-request",
    response_model=ManagedFlightRequestRead,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(upload_limit)  # type: ignore[misc]  # strict cost-tier: sends an email
async def request_managed_flight(
    request: Request,  # required positional for slowapi key extraction
    inspection_id: UUID,
    payload: ManagedFlightRequestCreate,
    user: CurrentUser = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> ManagedFlightRequestRead:
    """Request a platform pilot to fly this inspection (Move #4).

    The operator picks a pilot from ``GET /pilots/available`` and posts it
    here; a dispatch record is created and the matched pilot is emailed. Admin
    only — the org owner schedules the inspection team. Org-scoped: the
    inspection must belong to the caller's org (404 otherwise)."""
    return await managed_flight_service.request_flight(
        session, user.organization_id, user.id, inspection_id, payload,
    )


@router.get(
    "/{inspection_id}/managed-flight-request",
    response_model=ManagedFlightRequestDetail | None,
)
async def get_managed_flight(
    inspection_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ManagedFlightRequestDetail | None:
    """The latest managed-flight request + pilot for this inspection, or null.

    Readable by any org member (customer-facing "who's flying my site" row).
    Org-scoped: 404 when the inspection isn't the caller's."""
    org_ids = await org_access.accessible_org_ids(session, user)
    return await managed_flight_service.get_for_inspection(
        session, org_ids, inspection_id,
    )
