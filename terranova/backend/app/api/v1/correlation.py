from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import (
    CurrentUser,
    get_current_user,
    require_staff_or_role,
)
from app.schemas.correlation import InverterDataIngestResult, SiteCorrelation
from app.services import correlation_service, site_access

router = APIRouter(prefix="/sites", tags=["correlation"])


@router.post(
    "/{site_id}/inverter-data",
    response_model=InverterDataIngestResult,
    status_code=status.HTTP_201_CREATED,
)
async def upload_inverter_data(
    site_id: UUID,
    file: UploadFile = File(..., description="SCADA CSV export"),
    # SCADA upload is a data write — admin/analyst or staff (viewers read-only).
    user: CurrentUser = Depends(require_staff_or_role("admin", "analyst")),
    session: AsyncSession = Depends(get_db),
) -> InverterDataIngestResult:
    if file.size is not None and file.size > 50 * 1024 * 1024:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            "CSV exceeds 50 MB. Compress or split before upload.",
        )
    body = await file.read()
    source = file.filename or "upload"
    return await correlation_service.ingest_inverter_csv(
        session, user.organization_id, site_id, body, source=source
    )


@router.get("/{site_id}/correlation", response_model=SiteCorrelation)
async def get_site_correlation(
    site_id: UUID,
    window_days: int = Query(30, ge=1, le=365),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> SiteCorrelation:
    site_access.ensure_site_visible(
        await site_access.visible_site_ids(session, user), site_id
    )
    return await correlation_service.build_correlation(
        session, user.organization_id, site_id, window_days=window_days,
        user_role=user.role,
    )
