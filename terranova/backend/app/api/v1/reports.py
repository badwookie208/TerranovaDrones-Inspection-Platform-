from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user
from app.middleware.rate_limit import limiter, upload_limit
from app.schemas.report import ReportRead
from app.schemas.report_job import ReportJobEnqueueResponse, ReportJobRead
from app.services import report_job_service, report_service

router = APIRouter(tags=["reports"])


@router.post(
    "/inspections/{inspection_id}/reports",
    response_model=ReportRead,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(upload_limit)  # type: ignore[misc]
async def generate_inspection_report(
    request: Request,
    inspection_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ReportRead:
    return await report_service.generate_report(
        session,
        user.organization_id,
        inspection_id,
        generated_by=user.id,
    )


@router.get(
    "/inspections/{inspection_id}/reports",
    response_model=list[ReportRead],
)
async def list_inspection_reports(
    inspection_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[ReportRead]:
    return await report_service.list_reports(
        session, user.organization_id, inspection_id
    )


@router.get("/reports/{report_id}", response_model=ReportRead)
async def get_report(
    report_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ReportRead:
    return await report_service.get_report(
        session, user.organization_id, report_id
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
async def enqueue_report_job_endpoint(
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
    job = await report_job_service.get_job(
        session, org_id=user.organization_id, job_id=job_id
    )
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report job not found")
    return ReportJobRead.model_validate(job)
