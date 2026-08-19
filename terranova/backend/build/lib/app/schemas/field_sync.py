from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.defect import DefectRead
from app.schemas.inspection import InspectionRead
from app.schemas.site import SiteRead


class FieldSyncResponse(BaseModel):
    """One site's delta for the offline mobile client. Everything with
    updated_at >= the requested cursor (or everything on an initial sync).
    `cursor` is the new high-watermark to send back next time. `deleted_ids`
    are defect tombstones (empty in v1 — defects aren't hard-deleted in the
    field workflow; see the arc memo)."""

    cursor: datetime
    site: SiteRead
    inspections: list[InspectionRead]
    defects: list[DefectRead]
    deleted_ids: list[UUID] = Field(default_factory=list)
