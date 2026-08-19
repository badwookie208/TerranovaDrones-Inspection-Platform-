from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user
from app.middleware.rate_limit import limiter, upload_limit
from app.schemas.report import ReportRead
from app.schemas.report_job import ReportJobEnqueueResponse, ReportJobRead
from app.services import org_access, report_job_service, report_service, site_access

router = APIRouter(tags=["reports"])


@router.get(
    "/inspections/{inspection_id}/reports",
    response_model=list[ReportRead],
)
async def list_inspection_reports(
    inspection_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[ReportRead]:
    visible = await site_access.visible_site_ids(session, user)
    org_ids = await org_access.accessible_org_ids(session, user)
    return await report_service.list_reports(
        session, org_ids, inspection_id, visible
    )


@router.get("/reports/{report_id}", response_model=ReportRead)
async def get_report(
    report_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ReportRead:
    visible = await site_access.visible_site_ids(session, user)
    org_ids = await org_access.accessible_org_ids(session, user)
    return await report_service.get_report(
        session, org_ids, report_id, visible
    )


# ---- Async report-job endpoints (PDF render off the request path) ----
#
# Backgrounds PDF generation via the Postgres SKIP LOCKED queue. Enqueue
# returns immediately with a job_id; frontend polls /reports/jobs/{id}
# until status == "completed" (then use report_id to fetch the row).
# See scripts/report_worker.py for the worker loop.


@router.post(
    "/inspections/{inspection_id}/reports/jobs",
    response_model=ReportJobEnqueueResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
@limiter.limit(upload_limit)  # type: ignore[misc]
async def enqueue_report_job_endpoint(
    request: Request,
    inspection_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ReportJobEnqueueResponse:
    """Enqueue an async PDF render. Returns 202 with the job_id — the
    render happens in the worker service; poll GET /reports/jobs/{job_id}
    for status."""
    await report_job_service._verify_inspection_in_org(
        session, org_id=user.organization_id, inspection_id=inspection_id
    )
    job = await report_job_service.enqueue_report_job(
        session,
        org_id=user.organization_id,
        inspection_id=inspection_id,
        requested_by=user.id,
    )
    return ReportJobEnqueueResponse(job_id=job.id, status=job.status)  # type: ignore[arg-type]


@router.get("/reports/jobs/{job_id}", response_model=ReportJobRead)
async def get_report_job_endpoint(
    job_id: int,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ReportJobRead:
    """Poll for job status. Frontend calls this every ~5s while status
    is pending / claimed / rendering. Cross-org fetch returns 404 per
    the info-theoretic multi-tenant isolation pattern."""
    org_ids = await org_access.accessible_org_ids(session, user)
    job = await report_job_service.get_job(
        session, org_ids=org_ids, job_id=job_id
    )
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report job not found")
    return ReportJobRead.model_validate(job)
