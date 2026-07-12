"""Customer notifications feed schemas.

The feed is a derived, read-watermarked view over the same event sources the
dashboard "recent activity" widget unions (see app/services/dashboard_service.py):
completed inspections, critical defects, and new reports. There is no
`notifications` table — items are computed on read. See
docs/scoping/customer-notifications-hub-2026-07-12.md.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

# Deliberately mirrors dashboard.ActivityKind so the frontend can share
# icon/label mappings between the dashboard activity feed and this page.
NotificationKind = Literal[
    "inspection_completed",
    "critical_defect_detected",
    "report_generated",
]


class NotificationItem(BaseModel):
    kind: NotificationKind
    timestamp: datetime
    site_id: UUID
    site_name: str
    target_id: UUID
    description: str
    # True when this item's timestamp is at or before the user's read
    # watermark. Lets the UI style already-seen items without a second call.
    read: bool


class NotificationFeed(BaseModel):
    items: list[NotificationItem]
    unread_count: int
    read_at: datetime | None
    limit: int
    offset: int


class UnreadCount(BaseModel):
    unread_count: int


class MarkReadResponse(BaseModel):
    read_at: datetime
