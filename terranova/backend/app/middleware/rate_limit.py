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
- **Key function**: `get_client_ip` (custom) — walking `X-Forwarded-For`
  from the RIGHT, the first entry that is public and not one of
  `rate_limit_trusted_proxies` (the edge's own addresses, measured, default
  none); falls back to `request.client.host` when the header is absent
  (local dev, tests). 🔴 It used to take the
  LEFTMOST entry on the belief that Render overwrites the header with
  the real client first. Render staff said so in 2021; a user measured
  in 2024 that Render only APPENDS to a client-supplied header, in
  which case the leftmost entry is whatever the client typed and every
  request can land in a fresh bucket (security review 2026-10-19 /
  2026-10-22). The rightmost public entry is the one the trusted edge
  saw under BOTH models, unless the edge appends a public hop of its
  own — which `GET /api/v1/ops/client-ip` (staff) exists to reveal; list
  that hop in `rate_limit_trusted_proxies` from the measurement (a
  trust SET, not a hop COUNT: a wrong count would silently hand the
  key back to the caller, a wrong set keys everyone to the hop —
  visible). `get_settings` is cached, so the setting takes effect on
  the next deploy. uvicorn here is started without `--proxy-headers`,
  so `request.client.host` is Render's peer address in prod, never the
  client: the fallback is for direct connections only. Two spellings
  the review found that would otherwise hand the key back to the
  caller: an entry the edge writes as `ip:port` or `[v6]` (parsed), and
  a DUPLICATED header (every copy is read, joined in order). An entry
  that still does not parse STOPS the walk and is the key itself —
  one visible shared bucket rather than a walk into caller-typed text.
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
from app.core.logging import get_logger

log = get_logger(__name__)

_settings = get_settings()


def _parse_address(entry: str):
    """The address an X-Forwarded-For entry names, or ``None`` when it
    names none. Proxies write a client as ``ip``, ``ip:port``, ``[v6]`` or
    ``[v6]:port``; `ipaddress` reads only the first, and an entry it cannot
    read must not be mistaken for a non-address (review 2026-10-22: a
    bracketed or ported edge entry skipped as "not public" walked the key
    back into the caller's own text)."""
    text = entry.strip()
    if text.startswith("["):
        close = text.find("]")
        if close < 0:
            return None
        text = text[1:close]
    elif text.count(":") == 1:                    # v4:port — a lone colon
        text = text.split(":", 1)[0]
    try:
        return ipaddress.ip_address(text)
    except ValueError:
        return None


def _is_public(addr) -> bool:
    """True for a routable address. `is_global` already excludes private,
    loopback, link-local, carrier-grade NAT (100.64/10), reserved and the
    RFC 5737 documentation ranges; it does NOT exclude multicast, which is
    no caller's address either."""
    return addr.is_global and not addr.is_multicast


def _trusted_networks(spec: str) -> list:
    """The edge's own addresses, as networks, from a comma-separated setting
    of IPs or CIDRs. An entry that does not parse is ignored, loudly."""
    out = []
    for item in (spec or "").split(","):
        item = item.strip()
        if not item:
            continue
        try:
            out.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            log.warning("rate_limit_trusted_proxies_bad_entry", entry=item)
    return out


def pick_client_ip(xff: str | None, peer: str, trusted_proxies: str = "") -> str:
    """The rate-limit key for one request.

    Walk the entries of ``xff`` from the RIGHT and return the first that is
    public and not one of ``trusted_proxies`` (the edge's own addresses);
    an entry that names no address stops the walk and is the key itself;
    no entry at all falls back to the rightmost entry, else ``peer``.

    Why rightmost: every entry to the LEFT of the one the trusted edge
    added is the caller's own text. Why public: an edge that appends its
    internal hop (10.x, 172.16/12) after the client must not make that hop
    the key for everyone. Why a trust SET and not a hop COUNT: an edge that
    appends a PUBLIC hop is recognised only by measurement
    (`/ops/client-ip`); a wrong set keys everyone to that hop (visible),
    a wrong count hands the key back to the caller (invisible). Why stop at
    an unparsable entry: skipping it walks into caller-typed text; keying
    on it gives at worst one shared, visible bucket. Pure, so the rule is
    testable without a request object.
    """
    entries = [e.strip() for e in (xff or "").split(",") if e.strip()]
    trusted = _trusted_networks(trusted_proxies)
    for entry in reversed(entries):
        addr = _parse_address(entry)
        if addr is None:
            return entry                            # stop: never walk past it
        if any(addr in net for net in trusted):
            continue
        if _is_public(addr):
            return str(addr)
    if entries:
        return entries[-1]
    return peer


def _forwarded_for(request: Request) -> str | None:
    """Every X-Forwarded-For header on the request, joined in order with
    ", " (the HTTP/1.1 combining rule), or ``None``. `headers.get` returns
    only the FIRST copy, so a caller sending the header twice would have
    keyed on its own first copy whatever the edge appended to the last."""
    values = request.headers.getlist("x-forwarded-for")
    return ", ".join(v for v in values if v and v.strip()) or None


def get_client_ip(request: Request) -> str:
    """slowapi key function: see :func:`pick_client_ip` and the module
    docstring. `get_settings` is cached for the process, so the trusted
    list takes effect on the next deploy."""
    return pick_client_ip(
        _forwarded_for(request),
        get_remote_address(request),
        get_settings().rate_limit_trusted_proxies,
    )


def client_ip_report(request: Request) -> dict:
    """What the limiter sees for THIS request: every X-Forwarded-For header
    as sent, the joined value the rule reads, the peer address, the trusted
    list and the key. Served staff-only by ``GET /api/v1/ops/client-ip`` so
    Render's header model can be measured from a host with a known egress
    address instead of assumed — with THREE requests: bare, with a spoofed
    header, and with the header sent twice (the review's two spellings
    that a bare request cannot reveal)."""
    trusted = get_settings().rate_limit_trusted_proxies
    joined = _forwarded_for(request)
    peer = get_remote_address(request)
    return {
        "x_forwarded_for_headers": request.headers.getlist("x-forwarded-for"),
        "x_forwarded_for": joined,
        "peer": peer,
        "trusted_proxies": trusted,
        "rate_limit_key": pick_client_ip(joined, peer, trusted),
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
    """Standard 429 response with Retry-After header per RFC 6585.

    Logged with the KEY the limiter used, the raw header and the path: a
    shared-bucket misconfiguration (every caller keyed to the edge's own
    hop) shows up as one key behind every 429, and nothing else records
    it — the audit log skips 429s and the access log prints the peer,
    which in prod is the edge for everyone (review 2026-10-22)."""
    try:
        log.warning(
            "rate_limit_exceeded",
            path=request.url.path,
            rate_limit_key=get_client_ip(request),
            x_forwarded_for=_forwarded_for(request),
            limit=str(exc.detail),
        )
    except Exception:  # noqa: BLE001 - a log line must never turn a 429 into a 500
        pass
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
