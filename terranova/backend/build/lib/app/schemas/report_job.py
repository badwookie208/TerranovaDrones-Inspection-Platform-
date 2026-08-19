"""Report-job schemas — async PDF-render queue."""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


ReportJobStatus = Literal["pending", "claimed", "rendering", "completed", "failed"]


class ReportJobEnqueueResponse(BaseModel):
    """POST /api/v1/inspections/{id}/reports/jobs response — the caller
    starts polling `job_id` immediately; do not echo the full row here."""
    job_id: int
    status: ReportJobStatus


class ReportJobRead(BaseModel):
    """Poll response. `report_id` populated only when status='completed';
    `error_message` populated only when status='failed'."""
    id: int
    inspection_id: UUID
    status: str
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    error_message: str | None
    report_id: UUID | None
    attempt_count: int
    requested_by: UUID | None

    model_config = {"from_attributes": True}
