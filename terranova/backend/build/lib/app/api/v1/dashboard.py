from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user
from app.schemas.dashboard import PortfolioDashboard
from app.services import dashboard_service, org_access

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/portfolio", response_model=PortfolioDashboard)
async def get_portfolio(
    since: datetime | None = Query(
        None,
        description=(
            "Cutoff for 'new since' counts and recent activity. Defaults to 7 "
            "days ago when omitted. Send the user's last-visit timestamp from "
            "the client to compute 'new since you were last here'."
        ),
    ),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> PortfolioDashboard:
    org_ids = await org_access.accessible_org_ids(session, user)
    return await dashboard_service.build_portfolio(session, org_ids, since)
