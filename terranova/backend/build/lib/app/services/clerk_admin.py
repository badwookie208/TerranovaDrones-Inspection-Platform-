"""Clerk Backend API calls (server-to-server, `sk_…` secret).

Currently just customer invitations for in-app onboarding
(customer-onboarding-2026-07-11.md PR 3). Kept separate from the webhook
service (inbound) — this is the outbound direction.
"""
from __future__ import annotations

import httpx

from app.core.config import Settings
from app.core.logging import get_logger

log = get_logger(__name__)

_CLERK_API = "https://api.clerk.com/v1"


class ClerkInviteError(Exception):
    """Raised when Clerk rejects an invitation request (non-2xx)."""


async def send_customer_invitation(
    email: str, settings: Settings, *, redirect_url: str | None = None
) -> bool:
    """Send a Clerk invitation so the customer can sign up under restricted mode.

    Returns True if Clerk accepted the invitation, False if skipped because no
    secret is configured (dev/CI). Raises ClerkInviteError on an API rejection
    so the caller can surface "invite failed — resend" without losing the org +
    pending user it already created.
    """
    secret = settings.clerk_secret_key.strip()
    if not secret:
        log.info("clerk_invitation_skipped_no_secret", email=email)
        return False

    body: dict[str, object] = {"email_address": email, "notify": True}
    if redirect_url:
        body["redirect_url"] = redirect_url

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            f"{_CLERK_API}/invitations",
            headers={"Authorization": f"Bearer {secret}"},
            json=body,
        )
    if resp.status_code // 100 == 2:
        log.info("clerk_invitation_sent", email=email)
        return True

    # Clerk returns 400/422 with a machine-readable `errors[].code`. The common
    # benign case is an already-invited / already-existing email — surface it.
    detail = ""
    try:
        detail = ";".join(
            e.get("code", "") for e in (resp.json().get("errors") or [])
        )
    except Exception:  # pragma: no cover — non-JSON error body
        detail = resp.text[:200]
    log.warning(
        "clerk_invitation_rejected",
        email=email,
        status=resp.status_code,
        detail=detail,
    )
    raise ClerkInviteError(detail or f"Clerk returned {resp.status_code}")
