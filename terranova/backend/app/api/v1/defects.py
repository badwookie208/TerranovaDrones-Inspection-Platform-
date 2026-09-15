from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.ingestion.storage import make_store_from_settings
from app.middleware.audit import route_audit
from app.middleware.auth import (
    CurrentUser,
    get_current_user,
    require_role,
    require_staff,
    require_staff_or_role,
)
from app.middleware.rate_limit import limiter, upload_limit
from app.schemas.common import Paginated
from app.schemas.defect import (
    AssetPath, DefectCreate, DefectRead, DefectUpdate, DefectVisibilityUpdate,
)
from app.services import defect_service, org_access, site_access
from app.services.image_utils import normalize_image_for_web

router = APIRouter(prefix="/defects", tags=["defects"])


@router.get("", response_model=Paginated[DefectRead])
async def list_defects(
    site_id: UUID | None = Query(None),
    inspection_id: UUID | None = Query(None),
    severity_min: int | None = Query(None, ge=1, le=5),
    status_: str | None = Query(None, alias="status"),
    date_from: datetime | None = Query(None),
    date_to: datetime | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    pending_field_assessment: bool = Query(
        False,
        description=(
            "Only findings with a field assessment the office has not yet "
            "confirmed or rejected — the office review queue."
        ),
    ),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Paginated[DefectRead]:
    visible = await site_access.visible_site_ids(session, user)
    org_ids = await org_access.accessible_org_ids(session, user)
    items, total = await defect_service.list_for_org(
        session,
        org_ids,
        site_id,
        inspection_id,
        severity_min,
        status_,
        date_from,
        date_to,
        page,
        page_size,
        user_role=user.role,
        visible_sites=visible,
        is_staff=user.is_platform_staff,
        pending_field_assessment=pending_field_assessment,
    )
    return Paginated(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=DefectRead, status_code=status.HTTP_201_CREATED)
async def create_defect(
    payload: DefectCreate,
    # Data write: admin/analyst or staff. (Bulk ingestion writes directly via
    # the pipeline, not this endpoint.)
    user: CurrentUser = Depends(require_staff_or_role("admin", "analyst")),
    session: AsyncSession = Depends(get_db),
) -> DefectRead:
    return await defect_service.create(session, user.organization_id, payload)


@router.get("/{defect_id}", response_model=DefectRead)
async def get_defect(
    defect_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DefectRead:
    visible = await site_access.visible_site_ids(session, user)
    org_ids = await org_access.accessible_org_ids(session, user)
    return await defect_service.get(
        session, org_ids, defect_id, user_role=user.role,
        visible_sites=visible, is_staff=user.is_platform_staff,
    )


@router.patch("/{defect_id}", response_model=DefectRead)
async def update_defect(
    request: Request,
    defect_id: UUID,
    payload: DefectUpdate,
    # Editing a defect is a data write — admin/analyst or staff, org-wide.
    # `field_tech` is also allowed, but narrowly: only on a site they are
    # assigned to, and only to close the work out (status + notes). Closing
    # out a dispatched job IS the mobile app's whole purpose, and before this
    # every Mark-resolved a technician tapped returned 403 — which the app
    # swallowed and painted as a green tick. Viewers remain read-only.
    user: CurrentUser = Depends(
        require_staff_or_role("admin", "analyst", site_access.FIELD_TECH_ROLE)
    ),
    session: AsyncSession = Depends(get_db),
) -> DefectRead:
    # None for org-wide roles; the assigned-site set for a field_tech.
    visible = await site_access.visible_site_ids(session, user)
    restricted = (
        user.role == site_access.FIELD_TECH_ROLE and not user.is_platform_staff
    )

    # What was ASKED for goes on the audit row BEFORE the service runs, so a
    # refused write (403 on a field the role may not touch, 404 on a site the
    # technician is not assigned to) still records which field or status was
    # attempted. That is the security signal the audit log exists for, and
    # until now every such row read `update` / `{}`.
    requested = payload.model_dump(exclude_unset=True)
    requested_extra: dict = {"requested_fields": sorted(requested)}
    if requested.get("status") is not None:
        requested_extra["requested_status"] = requested["status"]
    route_audit(request, None, requested_extra)

    audit: dict = {}
    result = await defect_service.update(
        session,
        user.organization_id,
        defect_id,
        payload,
        actor_user_id=user.id,
        # Drives the NERC CIP gate. field_tech does NOT bypass it, so without
        # this a technician could PATCH a BCSI substation defect whose GET
        # returns 404 — and read it back, signed image URLs included.
        user_role=user.role,
        visible_sites=visible,
        writable_fields=(
            defect_service.FIELD_TECH_WRITABLE_FIELDS if restricted else None
        ),
        allowed_statuses=(
            defect_service.FIELD_TECH_STATUSES if restricted else None
        ),
        audit=audit,
        # "Field proposes, office confirms": decides which half of the
        # assessment exchange this caller may write.
        field_actor=restricted,
    )
    # What CHANGED: the transition names the action (dismiss / resolve /
    # reopen / ...) so the audit page no longer shows "update" for the one
    # write that moves a finding to "not real".
    route_audit(request, audit.pop("action", None), audit)
    return result


@router.get("/{defect_id}/asset-path", response_model=AssetPath)
async def get_defect_asset_path(
    defect_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> AssetPath:
    visible = await site_access.visible_site_ids(session, user)
    org_ids = await org_access.accessible_org_ids(session, user)
    return await defect_service.get_asset_path(
        session, org_ids, defect_id, visible_sites=visible,
        is_staff=user.is_platform_staff, user_role=user.role,
    )


@router.post("/{defect_id}/visibility", response_model=DefectRead)
async def set_defect_visibility(
    defect_id: UUID,
    payload: DefectVisibilityUpdate,
    user: CurrentUser = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> DefectRead:
    """Publish/unpublish a defect to the customer (Terranova staff only).
    Staff can reach any defect across all orgs, so this can un-hide a defect
    that non-staff can no longer see. Curation lever behind the
    operator-owned-data model (the online analog of the operator app's
    NERC-CIP deliverable gate)."""
    org_ids = await org_access.accessible_org_ids(session, user)
    return await defect_service.set_visibility(
        session, org_ids, defect_id, payload.visible
    )


_ALLOWED_PHOTO_TYPES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/heic",
    "image/heif",
    "image/webp",
}


@router.post("/{defect_id}/photos", response_model=DefectRead)
@limiter.limit(upload_limit)  # type: ignore[misc]
async def upload_defect_photo(
    request: Request,  # required positional for slowapi key extraction
    defect_id: UUID,
    file: UploadFile = File(..., description="Field-tech photo from a phone camera"),
    user: CurrentUser = Depends(require_role("field_tech", "admin")),
    session: AsyncSession = Depends(get_db),
) -> DefectRead:
    """Attach a field-tech photo to a defect.

    Restricted to `field_tech` and `admin` roles (analysts and viewers are
    read-only on defect annotations). Uploads to
    `sites/{site_id}/inspections/{inspection_id}/defects/{defect_id}/photos/{n}.{ext}`
    and appends an entry to the defect's `correlation_notes` JSONB:
    `{"kind": "field_photo", "url": ..., "uploaded_at": ..., "uploaded_by": ...}`.
    HEIC uploads (iPhone default) are converted to JPEG before being stored
    so the web preview + PDF renderer can display them.
    """
    if file.content_type and file.content_type not in _ALLOWED_PHOTO_TYPES:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"Unsupported photo content type: {file.content_type}",
        )
    if file.size is not None and file.size > 20 * 1024 * 1024:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            "Photo exceeds 20 MB.",
        )

    body = await file.read()
    suffix = Path(file.filename or "photo.jpg").suffix or ".jpg"

    with tempfile.NamedTemporaryFile("wb", suffix=suffix, delete=False) as tmp:
        tmp.write(body)
        tmp_path = Path(tmp.name)
    # Convert HEIC → JPEG (in place or to a sibling file) before upload.
    tmp_path, suffix = normalize_image_for_web(tmp_path, suffix)
    try:
        result = await defect_service.attach_photo(
            session,
            org_id=user.organization_id,
            defect_id=defect_id,
            local_path=tmp_path,
            suffix=suffix,
            uploader_id=user.id,
            store=make_store_from_settings(),
            # Same per-site gate as every other defect surface: a field_tech
            # may only annotate a defect on a site they are assigned to. And
            # the same CIP gate — this response carries signed image URLs.
            visible_sites=await site_access.visible_site_ids(session, user),
            user_role=user.role,
        )
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass
    return result


@router.delete("/{defect_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_defect(
    defect_id: UUID,
    # Destructive: deleting an operator-curated defect is admin (or staff) only.
    user: CurrentUser = Depends(require_staff_or_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> None:
    await defect_service.delete(session, user.organization_id, defect_id)
