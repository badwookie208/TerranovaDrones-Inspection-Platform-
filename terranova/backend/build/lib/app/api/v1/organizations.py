from __future__ import annotations

import tempfile
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.ingestion.storage import make_store_from_settings
from app.middleware.auth import (
    CurrentUser,
    get_current_user,
    require_staff,
    require_staff_or_role,
)
from app.middleware.rate_limit import limiter, upload_limit
from app.schemas.common import Paginated
from app.schemas.organization import (
    OrganizationCreate,
    OrganizationRead,
    OrganizationUpdate,
    SubOrgCreate,
)
from app.services import org_access, organization_service
from app.services.image_utils import normalize_image_for_web

router = APIRouter(prefix="/organizations", tags=["organizations"])


def _authorize_manage_hierarchy(user: CurrentUser, parent_org_id: UUID) -> None:
    """A sub-org may be created/managed by Terranova staff (any parent) or by
    the parent org's own admin. Everyone else is 403."""
    if user.is_platform_staff:
        return
    if user.role == "admin" and user.organization_id == parent_org_id:
        return
    raise HTTPException(
        status.HTTP_403_FORBIDDEN,
        "Requires platform staff or the parent organization's admin",
    )


@router.get("", response_model=Paginated[OrganizationRead])
async def list_organizations(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Paginated[OrganizationRead]:
    items, total = await organization_service.list_for_user(
        session, user.organization_id, page, page_size
    )
    return Paginated(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=OrganizationRead, status_code=status.HTTP_201_CREATED)
async def create_organization(
    payload: OrganizationCreate,
    # Creating a top-level customer Organization is a Terranova onboarding
    # action — platform staff only. Previously gated on get_current_user, which
    # let ANY authenticated user (even a customer VIEWER) create a top-level org.
    # Sub-orgs have their own (staff-or-parent-admin) gate via /sub-orgs.
    _user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> OrganizationRead:
    return await organization_service.create(session, payload)


@router.get("/me", response_model=OrganizationRead)
async def get_my_organization(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> OrganizationRead:
    return await organization_service.get(
        session, user.organization_id, user.organization_id
    )


_ALLOWED_LOGO_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/svg+xml", "image/webp"}


@router.post("/me/logo", response_model=OrganizationRead)
@limiter.limit(upload_limit)  # type: ignore[misc]
async def upload_my_organization_logo(
    request: Request,
    file: UploadFile = File(...),
    # Org branding write: admin/analyst or staff (viewers read-only).
    user: CurrentUser = Depends(require_staff_or_role("admin", "analyst")),
    session: AsyncSession = Depends(get_db),
) -> OrganizationRead:
    """Upload an organization logo; flows into report cover pages.

    Stores the image in the configured object store at
    `orgs/{org_id}/logo{.ext}` and patches `organizations.logo_url`.
    """
    if file.content_type and file.content_type not in _ALLOWED_LOGO_TYPES:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"Unsupported logo content type: {file.content_type}",
        )
    if file.size is not None and file.size > 5 * 1024 * 1024:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            "Logo exceeds 5 MB.",
        )

    body = await file.read()
    suffix = Path(file.filename or "logo.png").suffix or ".png"
    with tempfile.NamedTemporaryFile("wb", suffix=suffix, delete=False) as tmp:
        tmp.write(body)
        tmp_path = Path(tmp.name)
    # Convert HEIC → JPEG if the operator uploaded from an iPhone.
    tmp_path, suffix = normalize_image_for_web(tmp_path, suffix)
    try:
        store = make_store_from_settings()
        key = f"orgs/{user.organization_id}/logo{suffix}"
        url = store.upload(tmp_path, key)
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass

    return await organization_service.update(
        session,
        user.organization_id,
        user.organization_id,
        OrganizationUpdate(logo_url=url),
    )


@router.get("/{organization_id}/sub-orgs", response_model=list[OrganizationRead])
async def list_sub_orgs(
    organization_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[OrganizationRead]:
    """Direct sub-orgs of an org the caller can access (their own subtree, or
    any org for staff). 404 if the org isn't in the caller's accessible set."""
    accessible = await org_access.accessible_org_ids(session, user)
    if organization_id not in accessible:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    return await organization_service.list_sub_orgs(session, organization_id)


@router.post(
    "/{parent_organization_id}/sub-orgs",
    response_model=OrganizationRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_sub_org(
    parent_organization_id: UUID,
    payload: SubOrgCreate,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> OrganizationRead:
    """Create a sub-org under a parent — Terranova staff (any parent) or the
    parent org's own admin. Depth <= 2 and slug uniqueness are enforced
    server-side (409 on a re-parent that would nest too deep / a dup slug)."""
    _authorize_manage_hierarchy(user, parent_organization_id)
    return await organization_service.create_sub_org(
        session, parent_organization_id, payload
    )


@router.get("/{organization_id}", response_model=OrganizationRead)
async def get_organization(
    organization_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> OrganizationRead:
    return await organization_service.get(session, user.organization_id, organization_id)


@router.patch("/{organization_id}", response_model=OrganizationRead)
async def update_organization(
    organization_id: UUID,
    payload: OrganizationUpdate,
    # Renaming / re-slugging / rewriting an org's settings is a
    # tenant-provisioning action — Terranova staff only. A customer's own admin
    # must NOT be able to rename their org (matches staff-only org creation).
    # Still scoped to the caller's own org by the service.
    user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> OrganizationRead:
    return await organization_service.update(
        session, user.organization_id, organization_id, payload
    )


@router.delete("/{organization_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_organization(
    organization_id: UUID,
    # Deleting an org cascades to all its sites/inspections/defects — a
    # destructive tenant-provisioning action, Terranova staff ONLY. Previously
    # any authenticated user (incl. a viewer) could wipe their own tenant.
    user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> None:
    await organization_service.delete(session, user.organization_id, organization_id)
