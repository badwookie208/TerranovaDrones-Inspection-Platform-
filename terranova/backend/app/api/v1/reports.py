from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user
from app.middleware.rate_limit import limiter, upload_limit
from app.schemas.report import ReportRead
from app.services import report_service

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
