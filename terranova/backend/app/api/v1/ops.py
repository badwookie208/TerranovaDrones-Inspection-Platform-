"""Operator probes — staff-only endpoints that report what the platform
sees, for settling deployment questions by measurement.

``GET /ops/client-ip`` returns the raw ``X-Forwarded-For`` header, the TCP
peer address and the rate-limit key the limiter derives from them. It exists
because Render's header behaviour is reported two ways (overwrite-first by
staff in 2021; append-only by a user's measurement in 2024) and the limiter's
key must be chosen from what the edge actually sends. Staff-only: the peer
address is Render-internal topology, and the header echo would otherwise be a
free oracle for anyone probing the limiter.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from starlette.requests import Request

from app.middleware.auth import CurrentUser, require_staff
from app.middleware.rate_limit import client_ip_report, limiter

router = APIRouter(prefix="/ops", tags=["ops"])


@router.get("/client-ip")
@limiter.exempt
async def client_ip(
    request: Request,
    _user: CurrentUser = Depends(require_staff),
) -> dict:
    """What the rate limiter sees for this request."""
    return client_ip_report(request)
