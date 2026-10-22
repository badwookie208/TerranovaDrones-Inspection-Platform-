"""Per-IP rate limiting via slowapi (Tier-S3 pilot-readiness).

Design:
- **Global default** applies to every v1 route via SlowAPIMiddleware.
- **Per-route overrides** via `@limiter.limit("5/minute")` on S3-cost
  endpoints (photo upload, report generation, org logo).
- **Exempt routes**: `/health`, `/api/v1/clerk/*` (webhook signs its
  own provenance; Clerk can burst on org provisioning).
- **Test env disabled**: the limiter is a no-op when
  `settings.rate_limit_enabled` is False (test conftest sets ENV=test
  which leaves enabled=True; we also expose `set_rate_limit_enabled()`
  for tests that want to verify the 429 path).
- **Key function**: `get_client_ip` (custom) — the RIGHTMOST public
  entry of `X-Forwarded-For`, after skipping `rate_limit_trusted_proxy_hops`
  trailing entries (default 0); falls back to `request.client.host`
  when the header is absent (local dev, tests). 🔴 It used to take the
  LEFTMOST entry on the belief that Render overwrites the header with
  the real client first. Render staff said so in 2021; a user measured
  in 2024 that Render only APPENDS to a client-supplied header, in
  which case the leftmost entry is whatever the client typed and every
  request can land in a fresh bucket (security review 2026-10-19 /
  2026-10-22). The rightmost public entry is the one the trusted edge
  saw under BOTH models, unless the edge appends a public hop of its
  own — which `GET /api/v1/ops/client-ip` (staff) exists to reveal;
  set the hops knob from that measurement. uvicorn here is started
  without `--proxy-headers`, so `request.client.host` is Render's peer
  address in prod, never the client: the fallback is for direct
  connections only.
- **Storage**: in-process memory (slowapi default). Fine for
  single-instance pilot. Multi-instance prod needs Redis backend; not
  scoped now.
"""
from __future__ import annotations

from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
import ipaddress

from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import get_settings


_settings = get_settings()


def _is_public(entry: str) -> bool:
    """True for a routable address. Private, loopback, link-local and
    carrier-grade NAT ranges are a proxy's or a LAN's, never the key for a
    public caller; an unparsable entry is not public either."""
    try:
        addr = ipaddress.ip_address(entry)
    except ValueError:
        return False
    return addr.is_global


def pick_client_ip(xff: str | None, peer: str, trusted_proxy_hops: int = 0) -> str:
    """The rate-limit key for one request: the rightmost PUBLIC entry of
    ``xff`` after dropping ``trusted_proxy_hops`` trailing entries, else the
    rightmost entry of any kind, else ``peer``.

    Why rightmost: every entry to the LEFT of the one the trusted edge added
    is the caller's own text. Why public: an edge that appends its internal
    hop (10.x, 172.16/12) after the client must not make that hop the key
    for everyone. Why a knob: an edge that appends a PUBLIC hop can only be
    recognised by measurement (`/ops/client-ip`), and then skipped by count.
    Pure, so the rule is testable without a request object.
    """
    entries = [e.strip() for e in (xff or "").split(",") if e.strip()]
    if trusted_proxy_hops > 0:
        entries = entries[:-trusted_proxy_hops] or entries[-1:]
    for entry in reversed(entries):
        if _is_public(entry):
            return entry
    if entries:
        return entries[-1]
    return peer


def get_client_ip(request: Request) -> str:
    """slowapi key function: see :func:`pick_client_ip` and the module
    docstring. The hops knob is read per request so an operator can set it
    from the probe's measurement without a code change."""
    return pick_client_ip(
        request.headers.get("X-Forwarded-For"),
        get_remote_address(request),
        get_settings().rate_limit_trusted_proxy_hops,
    )


def client_ip_report(request: Request) -> dict:
    """What the limiter sees for THIS request: the raw header, the peer
    address and the key it would use. Served staff-only by
    ``GET /api/v1/ops/client-ip`` so Render's header model can be measured
    from a host with a known egress address instead of assumed."""
    hops = get_settings().rate_limit_trusted_proxy_hops
    xff = request.headers.get("X-Forwarded-For")
    peer = get_remote_address(request)
    return {
        "x_forwarded_for": xff,
        "peer": peer,
        "trusted_proxy_hops": hops,
        "rate_limit_key": pick_client_ip(xff, peer, hops),
    }

# `enabled` is consulted at request time, NOT at module load — so tests
# can flip it without re-importing. `default_limits=[]` is used when
# disabled to make every check a no-op.
_default_limits = (
    [_settings.rate_limit_default] if _settings.rate_limit_enabled else []
)

limiter = Limiter(
    key_func=get_client_ip,
    default_limits=_default_limits,
    enabled=_settings.rate_limit_enabled,
    # headers_enabled=True requires every decorated route to accept a
    # `response: Response` parameter for header injection. Skipped for
    # pilot — X-RateLimit-Remaining etc. are nice-to-have, not load-bearing.
    headers_enabled=False,
)


#: Strict limit for S3-cost endpoints (defect-photo upload, report
#: generation, org-logo upload). Read once at module-load; restart
#: required to pick up env changes.
upload_limit: str = _settings.rate_limit_upload


def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Standard 429 response with Retry-After header per RFC 6585."""
    response = JSONResponse(
        status_code=429,
        content={
            "detail": (
                f"Rate limit exceeded: {exc.detail}. "
                "Retry after the period resets."
            )
        },
    )
    response.headers["Retry-After"] = "60"
    return response


__all__ = [
    "Limiter",
    "RateLimitExceeded",
    "SlowAPIMiddleware",
    "limiter",
    "rate_limit_exceeded_handler",
    "upload_limit",
]
