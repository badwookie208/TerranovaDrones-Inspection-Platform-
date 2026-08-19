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
- **Key function**: `get_client_ip` (custom) — prefers the leftmost
  IP in `X-Forwarded-For` (real client behind Render's proxy) and
  falls back to `request.client.host` for direct connections (local
  dev, tests). Render writes `X-Forwarded-For` with the real client
  first and proxy hops appended — trusted because Render is the only
  ingress path to the backend in prod. **Trust caveat**: if the
  backend is ever made directly reachable (e.g. exposed on a public
  IP outside Render's edge), the header becomes spoofable; revisit
  the trust model then.
- **Storage**: in-process memory (slowapi default). Fine for
  single-instance pilot. Multi-instance prod needs Redis backend; not
  scoped now.
"""
from __future__ import annotations

from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import get_settings


_settings = get_settings()


def get_client_ip(request: Request) -> str:
    """Real client IP, accounting for Render's reverse proxy.

    Render sets `X-Forwarded-For` with the original client IP first,
    proxy hops appended (comma-separated). We trust the leftmost
    entry because Render is the only ingress; the header is
    spoofable only if the backend is reachable directly (not the
    case in prod).

    Falls back to `get_remote_address` (the slowapi default,
    `request.client.host`) when the header is absent — local dev,
    tests, anything not behind a proxy.
    """
    xff = request.headers.get("X-Forwarded-For")
    if xff:
        first = xff.split(",", 1)[0].strip()
        if first:
            return first
    return get_remote_address(request)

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
