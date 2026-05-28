from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user
from app.schemas.report import ReportRead
from app.services import report_service

router = APIRouter(tags=["reports"])


@router.post(
    "/inspections/{inspection_id}/reports",
    response_model=ReportRead,
    status_code=status.HTTP_201_CREATED,
)
async def generate_inspection_report(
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
