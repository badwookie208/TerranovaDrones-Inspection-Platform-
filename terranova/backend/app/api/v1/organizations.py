from __future__ import annotations

import tempfile
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.ingestion.storage import make_store_from_settings
from app.middleware.auth import CurrentUser, get_current_user
from app.middleware.rate_limit import limiter, upload_limit
from app.schemas.common import Paginated
from app.schemas.organization import OrganizationCreate, OrganizationRead, OrganizationUpdate
from app.services import organization_service
from app.services.image_utils import normalize_image_for_web

router = APIRouter(prefix="/organizations", tags=["organizations"])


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
    _user: CurrentUser = Depends(get_current_user),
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
    user: CurrentUser = Depends(get_current_user),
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
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> OrganizationRead:
    return await organization_service.update(
        session, user.organization_id, organization_id, payload
    )


@router.delete("/{organization_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_organization(
    organization_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> None:
    await organization_service.delete(session, user.organization_id, organization_id)
