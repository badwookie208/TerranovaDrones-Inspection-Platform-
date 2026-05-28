from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ReportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    inspection_id: UUID
    version: int
    pdf_url: str
    generated_by: UUID | None
    template_version: str | None
    created_at: datetime
    updated_at: datetime
