from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.session import get_db
from app.services import clerk_webhook_service as svc

log = get_logger(__name__)

router = APIRouter(prefix="/clerk", tags=["clerk-webhooks"])


@router.post("/webhook", status_code=status.HTTP_200_OK)
async def clerk_webhook(
    request: Request, session: AsyncSession = Depends(get_db)
) -> dict:
    """Handle Clerk user.created / user.updated / user.deleted events.

    Verifies the svix signature when `CLERK_WEBHOOK_SIGNING_SECRET` is set.
    Skipped (with a warning) when blank — acceptable in dev, never in prod.
    """
    body = await request.body()
    try:
        svc.verify_signature(dict(request.headers), body)
    except svc.WebhookSignatureError as e:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            f"Webhook signature verification failed: {e}",
        )

    import json

    try:
        payload = json.loads(body)
    except json.JSONDecodeError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Invalid JSON: {e}")

    event_type = payload.get("type", "")
    data = payload.get("data") or {}

    log.info("clerk_webhook_received", type=event_type)

    if event_type in ("user.created", "user.updated"):
        user = await svc.upsert_user_from_clerk(session, data)
        return {"handled": event_type, "user_id": str(user.id) if user else None}
    if event_type == "user.deleted":
        deleted = await svc.delete_user_from_clerk(session, data)
        return {"handled": event_type, "deleted": deleted}

    if event_type in ("organization.created", "organization.updated"):
        org = await svc.upsert_organization_from_clerk(session, data)
        return {"handled": event_type, "organization_id": str(org.id) if org else None}
    if event_type == "organization.deleted":
        deleted = await svc.delete_organization_from_clerk(session, data)
        return {"handled": event_type, "deleted": deleted}

    if event_type in (
        "organizationMembership.created",
        "organizationMembership.updated",
    ):
        user = await svc.upsert_membership_from_clerk(session, data)
        return {"handled": event_type, "user_id": str(user.id) if user else None}
    if event_type == "organizationMembership.deleted":
        deleted = await svc.remove_membership_from_clerk(session, data)
        return {"handled": event_type, "deleted": deleted}

    # Unhandled event types (session.*, email.*, etc.) — log + 200 OK so Clerk
    # doesn't retry.
    log.info("clerk_webhook_unhandled_type", type=event_type)
    return {"handled": "noop", "type": event_type}
