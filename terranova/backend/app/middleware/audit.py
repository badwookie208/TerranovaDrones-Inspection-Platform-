"""Audit-log ASGI middleware.

Records every authenticated mutation (POST / PATCH / DELETE) to the
`audit_log` table. The scoping memo is `docs/scoping/
audit-logging-arc-2026-06-23.md`.

Policy summary (see memo for rationale):
- Mutations on `/api/v1/...` only — `/health` and `/clerk/webhook` excluded.
- 2xx and 4xx are recorded; 5xx is NOT (mid-flight failure; Sentry has the
  trace; no business event to record).
- GET is never audited (read volume would dominate; not required for pilot).
- Audit-log INSERT failures degrade silently (logged to structlog, not
  raised) — an audit-log outage must not block the customer's request.
"""
from __future__ import annotations

import re
from typing import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import get_logger
from app.db.models import AuditLog
from app.db.session import AsyncSessionLocal

log = get_logger(__name__)


_AUDITED_METHODS = {"POST", "PATCH", "DELETE"}
# Path prefix → (resource_type, regex extracting the {uuid} segment).
# Order matters — more specific patterns must come before less specific.
_RESOURCE_PATTERNS: list[tuple[str, str, re.Pattern]] = [
    ("inspection-report", "/api/v1/inspections/", re.compile(r"^/api/v1/inspections/(?P<uuid>[0-9a-f-]{36})/reports")),
    ("managed-flight-request", "/api/v1/inspections/", re.compile(r"^/api/v1/inspections/(?P<uuid>[0-9a-f-]{36})/managed-flight-request")),
    ("defect-photo", "/api/v1/defects/", re.compile(r"^/api/v1/defects/(?P<uuid>[0-9a-f-]{36})/photos")),
    ("site-inverter-data", "/api/v1/sites/", re.compile(r"^/api/v1/sites/(?P<uuid>[0-9a-f-]{36})/inverter-data")),
    ("site", "/api/v1/sites/", re.compile(r"^/api/v1/sites/(?P<uuid>[0-9a-f-]{36})")),
    ("inspection", "/api/v1/inspections/", re.compile(r"^/api/v1/inspections/(?P<uuid>[0-9a-f-]{36})")),
    ("defect", "/api/v1/defects/", re.compile(r"^/api/v1/defects/(?P<uuid>[0-9a-f-]{36})")),
    ("asset", "/api/v1/assets/", re.compile(r"^/api/v1/assets/(?P<uuid>[0-9a-f-]{36})")),
    ("organization", "/api/v1/organizations/", re.compile(r"^/api/v1/organizations/(?P<uuid>[0-9a-f-]{36})")),
    ("site", "/api/v1/sites", re.compile(r"^/api/v1/sites$")),
    ("inspection", "/api/v1/inspections", re.compile(r"^/api/v1/inspections$")),
    ("defect", "/api/v1/defects", re.compile(r"^/api/v1/defects$")),
    ("asset", "/api/v1/assets", re.compile(r"^/api/v1/assets$")),
    ("organization", "/api/v1/organizations", re.compile(r"^/api/v1/organizations(/me)?$")),
    ("feedback", "/api/v1/feedback", re.compile(r"^/api/v1/feedback$")),
]

# Exact paths excluded from auditing (out-of-band routes).
# ⚠️ `/version` joins `/health` here because both are OPS PROBES — polled by
# monitors and deploy checks rather than driven by a user. Auditing them buries
# real customer activity under machine traffic, and an audit log nobody can
# read through is the same as not having one.
_EXCLUDED_PATHS = frozenset({"/health", "/version"})
# Path-prefix exclusions (Clerk webhook signs its own provenance).
_EXCLUDED_PREFIXES = ("/api/v1/clerk/",)


def _extract_resource(path: str) -> tuple[str | None, str | None]:
    """Return (resource_type, resource_id) from an `/api/v1/...` path."""
    for resource_type, _prefix, pattern in _RESOURCE_PATTERNS:
        m = pattern.match(path)
        if m:
            groups = m.groupdict()
            return resource_type, groups.get("uuid")
    return None, None


def _derive_action(method: str, path: str) -> str:
    """Default action derivation from HTTP verb.

    A route that knows more than the verb — a defect PATCH that moved the
    status to `dismissed` is a *dismiss*, not an *update* — overrides this by
    setting ``request.state.audit_action`` (see `_record`). The default stays
    for every route that has not said anything.
    """
    if method == "POST":
        return "create"
    if method == "PATCH":
        return "update"
    if method == "DELETE":
        return "delete"
    return method.lower()


#: Attributes a route may set on ``request.state`` to enrich its audit row.
#: They are read AFTER the route returns, so a route that raised before
#: setting them leaves the row at the verb-derived default — a refused write
#: is still recorded, as `_should_audit` intends, just without the detail the
#: route never got far enough to know.
AUDIT_ACTION_STATE_ATTR = "audit_action"
AUDIT_EXTRA_STATE_ATTR = "audit_extra"


def route_audit(request: Request, action: str | None, extra: dict) -> None:
    """Attach a per-route action and context dict to this request's audit row.

    🔴 WHY THIS EXISTS. Every defect PATCH used to land as ``action="update"``
    with ``extra={}`` — a technician dismissing a finding, an analyst
    resolving one and a notes edit were the same row. The audit log is the
    only record of *who moved a finding to "not real"*, and it could not say
    that anyone had. The scoping memo deferred exactly this ("per-route
    callback populating `metadata`", PR β) and it never landed.

    `action` of ``None`` keeps the verb-derived default. `extra` is merged
    over whatever the route set earlier in the request, so a route can record
    what was REQUESTED before the service runs and what CHANGED after it —
    the 403 row for a refused write then still names the field that was
    refused.
    """
    if action is not None:
        setattr(request.state, AUDIT_ACTION_STATE_ATTR, action)
    merged = dict(getattr(request.state, AUDIT_EXTRA_STATE_ATTR, None) or {})
    merged.update(extra)
    setattr(request.state, AUDIT_EXTRA_STATE_ATTR, merged)


def _should_audit(request: Request, response: Response) -> bool:
    if request.method not in _AUDITED_METHODS:
        return False
    path = request.url.path
    if path in _EXCLUDED_PATHS:
        return False
    if any(path.startswith(p) for p in _EXCLUDED_PREFIXES):
        return False
    if not path.startswith("/api/v1/"):
        return False
    # Skip 5xx — request failed mid-flight; Sentry has the trace.
    # Skip 429 — request was rejected by the rate limiter; the audit log
    # is for legitimate authenticated mutations, not vectors an attacker
    # could use to flood it.
    if response.status_code == 429:
        return False
    return 200 <= response.status_code < 500


class AuditMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        if _should_audit(request, response):
            try:
                await self._record(request, response)
            except Exception as e:
                # An audit-log outage must not break the user's request.
                log.warning("audit_log_record_failed", error=str(e), path=request.url.path)
        return response

    async def _record(self, request: Request, response: Response) -> None:
        user = getattr(request.state, "user", None)
        # RequestIdMiddleware (outer) sets request.state.request_id before
        # dispatching, so it's available here even though the response
        # header isn't set until after this middleware returns.
        request_id = getattr(request.state, "request_id", None)
        path = request.url.path
        resource_type, resource_id_str = _extract_resource(path)

        # Authenticated mutations always have a user; if not, this is a 401
        # before the auth dep ran. Record it with actor_type='anonymous' so
        # the failed-auth signal isn't lost.
        if user is None:
            actor_type = "anonymous"
            actor_label = None
            user_id = None
            # Without an org we can't satisfy NOT NULL on organization_id;
            # skip the row entirely. Failed-anonymous auth is captured by
            # access logs + Sentry; the audit log is for org-scoped events.
            return

        # A route may have said what it actually did (`route_audit`); the
        # verb-derived default covers every route that has not.
        action = (
            getattr(request.state, AUDIT_ACTION_STATE_ATTR, None)
            or _derive_action(request.method, path)
        )
        extra = dict(getattr(request.state, AUDIT_EXTRA_STATE_ATTR, None) or {})

        async with AsyncSessionLocal() as session:
            entry = AuditLog(
                organization_id=user.organization_id,
                user_id=user.id,
                actor_type="user",
                actor_label=user.email,
                method=request.method,
                path=path,
                resource_type=resource_type,
                resource_id=resource_id_str,
                action=action,
                status_code=response.status_code,
                request_id=request_id,
                extra=extra,
            )
            session.add(entry)
            await session.commit()
