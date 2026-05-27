from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal, get_db
from app.middleware.auth import CurrentUser, get_current_user
from app.schemas.feedback import FeedbackCreate, FeedbackRead
from app.services import feedback_service

router = APIRouter(prefix="/feedback", tags=["feedback"])


@router.post("", response_model=FeedbackRead, status_code=status.HTTP_201_CREATED)
async def submit_feedback(
    payload: FeedbackCreate,
    background: BackgroundTasks,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> FeedbackRead:
    fb = await feedback_service.create_feedback(
        session, user.id, user.organization_id, payload
    )

    # Slack notification runs after the response is sent. Opens its own
    # session so it doesn't share state with the request-scoped one.
    async def _notify() -> None:
        async with AsyncSessionLocal() as s:
            await feedback_service.post_to_slack(s, fb)

    background.add_task(_notify)
    return fb
