"""In-app customer onboarding — staff only (customer-onboarding-2026-07-11.md PR 3).

POST /api/v1/onboarding/customer — create org + pending primary user + send a
Clerk invitation, in one Terranova-staff action. Replaces the Clerk-dashboard
+ raw-API dance that onboarding a customer used to require.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.middleware.auth import CurrentUser, require_staff
from app.schemas.onboarding import OnboardCustomerRequest, OnboardCustomerResponse
from app.services import onboarding_service

router = APIRouter(prefix="/onboarding", tags=["onboarding"])


@router.post("/customer", response_model=OnboardCustomerResponse, status_code=201)
async def onboard_customer(
    payload: OnboardCustomerRequest,
    _user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> OnboardCustomerResponse:
    return await onboarding_service.onboard_customer(
        session, payload, settings=settings
    )
