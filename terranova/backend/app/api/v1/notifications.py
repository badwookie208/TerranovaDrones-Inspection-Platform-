"""Customer notifications feed endpoints.

A derived, read-watermarked feed over completed inspections / critical defects /
new reports (see app/services/notification_service.py). Org-scoped via
accessible_org_ids, so a customer only ever sees their own subtree's events and
platform staff see across all orgs. No `notifications` table — items are
computed on read; "unread" is the single per-user `notifications_read_at`
watermark.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.middleware.auth import CurrentUser, get_current_user
from app.schemas.notification import (
    MarkReadResponse,
    NotificationFeed,
    UnreadCount,
)
from app.services import notification_service, org_access

router = APIRouter(prefix="/notifications", tags=["notifications"])


async def _read_at(session: AsyncSession, user_id: UUID) -> datetime | None:
    """Load the caller's notifications_read_at (CurrentUser doesn't carry it)."""
    return (
        await session.execute(
            select(User.notifications_read_at).where(User.id == user_id)
        )
    ).scalar_one()


@router.get("", response_model=NotificationFeed)
async def list_notifications(
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> NotificationFeed:
    """One page of the caller's notification feed, newest first, with the
    unread count and current read watermark."""
    org_ids = await org_access.accessible_org_ids(session, user)
    read_at = await _read_at(session, user.id)
    items = await notification_service.build_feed(
        session, org_ids, read_at=read_at, limit=limit, offset=offset
    )
    unread = await notification_service.count_unread(
        session, org_ids, read_at=read_at
    )
    return NotificationFeed(
        items=items,
        unread_count=unread,
        read_at=read_at,
        limit=limit,
        offset=offset,
    )


@router.get("/unread-count", response_model=UnreadCount)
async def get_unread_count(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> UnreadCount:
    """Cheap unread count for the sidebar badge — three COUNTs, no feed
    materialization."""
    org_ids = await org_access.accessible_org_ids(session, user)
    read_at = await _read_at(session, user.id)
    unread = await notification_service.count_unread(
        session, org_ids, read_at=read_at
    )
    return UnreadCount(unread_count=unread)


@router.post("/mark-read", response_model=MarkReadResponse)
async def mark_read(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> MarkReadResponse:
    """Mark the whole feed read — bumps the caller's watermark to now()."""
    read_at = await notification_service.mark_all_read(session, user.id)
    return MarkReadResponse(read_at=read_at)
