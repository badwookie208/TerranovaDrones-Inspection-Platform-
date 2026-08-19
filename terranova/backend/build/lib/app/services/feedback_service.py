"""Feedback submissions: persist to DB, fan out to Slack."""
from __future__ import annotations

from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import FeedbackSubmission, Organization, User
from app.schemas.feedback import FeedbackCreate, FeedbackRead

log = get_logger(__name__)


async def create_feedback(
    session: AsyncSession,
    user_id: UUID,
    organization_id: UUID,
    payload: FeedbackCreate,
) -> FeedbackRead:
    fb = FeedbackSubmission(
        user_id=user_id,
        organization_id=organization_id,
        message=payload.message,
        context=payload.context or {},
    )
    session.add(fb)
    await session.commit()
    await session.refresh(fb)
    return FeedbackRead.model_validate(fb)


async def post_to_slack(
    session: AsyncSession,
    feedback: FeedbackRead,
) -> None:
    """Background task: post the feedback to the configured Slack webhook.

    Best-effort. A Slack outage doesn't surface to the user; we log + move on.
    """
    settings = get_settings()
    url = settings.slack_feedback_webhook_url
    if not url:
        return

    # Enrich with user + org context for the Slack message
    user_email = "—"
    org_name = "—"
    if feedback.user_id:
        u = (
            await session.execute(
                select(User).where(User.id == feedback.user_id)
            )
        ).scalar_one_or_none()
        if u:
            user_email = u.email
    if feedback.organization_id:
        o = (
            await session.execute(
                select(Organization).where(Organization.id == feedback.organization_id)
            )
        ).scalar_one_or_none()
        if o:
            org_name = o.name

    ctx_pairs = [
        f"*{k}:* {v}" for k, v in (feedback.context or {}).items() if v is not None
    ][:6]

    payload = {
        "text": f"New Terranova feedback from {user_email} ({org_name})",
        "blocks": [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        f"*Feedback from {user_email}* — _{org_name}_\n\n"
                        f">{feedback.message[:1500]}"
                    ),
                },
            },
            *(
                [
                    {
                        "type": "context",
                        "elements": [
                            {"type": "mrkdwn", "text": " · ".join(ctx_pairs)},
                        ],
                    }
                ]
                if ctx_pairs
                else []
            ),
        ],
    }

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.post(url, json=payload)
            if r.status_code >= 300:
                log.warning(
                    "slack_webhook_non_2xx",
                    status=r.status_code,
                    body=r.text[:200],
                )
    except Exception as e:
        log.warning("slack_webhook_failed", error=str(e))
