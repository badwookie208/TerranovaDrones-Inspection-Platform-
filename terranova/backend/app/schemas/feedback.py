from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from app.core.object_urls import SignedJsonDict


class FeedbackCreate(BaseModel):
    message: str = Field(..., min_length=1, max_length=5000)
    context: dict = Field(
        default_factory=dict,
        description=(
            "Optional context: current page, user role, session id, etc. "
            "Surfaces in the Slack notification."
        ),
    )


class FeedbackRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    user_id: UUID | None
    organization_id: UUID | None
    message: str
    context: SignedJsonDict
    created_at: datetime
