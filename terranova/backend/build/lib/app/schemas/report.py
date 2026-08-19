from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from app.core.object_urls import SignedObjectUrl


class ReportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    inspection_id: UUID
    version: int
    pdf_url: SignedObjectUrl
    generated_by: UUID | None
    template_version: str | None
    created_at: datetime
    updated_at: datetime
