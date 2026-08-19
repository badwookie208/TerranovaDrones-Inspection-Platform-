"""Per-site YoY trend endpoint (G5).

Surfaces the operator-side YoY arc (#89-91 + #93) to the customer
Next.js frontend. The route is org-scoped via the authenticated user;
the service layer returns 404 for missing or cross-org sites per the
multi-tenant info-theoretic isolation pattern (#159).

See `docs/scoping/solar-substation-feature-stocktake-2026-06-24.md`
G5 for the strategic framing.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user
from app.schemas.site_yoy import SiteYoY
from app.services import org_access, site_access, site_yoy_service

router = APIRouter(prefix="/sites", tags=["site-yoy"])


@router.get("/{site_id}/yoy", response_model=SiteYoY)
async def get_site_yoy(
    site_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> SiteYoY:
    site_access.ensure_site_visible(
        await site_access.visible_site_ids(session, user), site_id
    )
    org_ids = await org_access.accessible_org_ids(session, user)
    return await site_yoy_service.get_site_yoy(
        session, org_ids, site_id,
    )
