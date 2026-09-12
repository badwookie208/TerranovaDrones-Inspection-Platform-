"""Clerk JWT verification + dev-bypass auth.

Authentication runs as a FastAPI dependency (`get_current_user`), not as an
ASGI middleware — that's the idiomatic FastAPI pattern and lets us inject the
DB session via the existing `get_db` dep. The "middleware" wording in the
prompt refers to the concept (a request-level interceptor), not Starlette's
specific middleware class.
"""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from uuid import UUID

import httpx
import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.db.models import Pilot, User
from app.db.session import get_db


# Refresh `users.last_seen_at` only when it's stale by this margin or more.
# Cuts authenticated-request writes from "one per request" to ~one per session.
_LAST_SEEN_FRESH_FOR = timedelta(minutes=5)


async def _touch_last_seen(session: AsyncSession, user: User) -> None:
    """Update users.last_seen_at when stale. Swallows any DB error — auth
    succeeds even if the touch fails."""
    now = datetime.now(timezone.utc)
    prev = user.last_seen_at
    if prev is not None:
        # Pydantic / SA may return tz-naive in older drivers; coerce to UTC.
        if prev.tzinfo is None:
            prev = prev.replace(tzinfo=timezone.utc)
        if now - prev < _LAST_SEEN_FRESH_FOR:
            return
    try:
        user.last_seen_at = now
        await session.commit()
    except Exception as e:
        log.warning("last_seen_touch_failed", user_id=str(user.id), error=str(e))
        try:
            await session.rollback()
        except Exception:
            pass

log = get_logger(__name__)


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    organization_id: UUID
    clerk_user_id: str
    email: str
    role: str
    is_platform_staff: bool = False


class _JWKSCache:
    """Caches the Clerk JWKS in-process. Refetches on a kid miss."""

    def __init__(self) -> None:
        self._keys: dict[str, dict] = {}

    async def get_key(self, jwks_url: str, kid: str) -> dict | None:
        if kid in self._keys:
            return self._keys[kid]
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(jwks_url)
            r.raise_for_status()
            data = r.json()
        self._keys = {k["kid"]: k for k in data.get("keys", [])}
        return self._keys.get(kid)


@lru_cache
def _jwks_cache() -> _JWKSCache:
    return _JWKSCache()


def _extract_bearer(request: Request) -> str | None:
    auth = request.headers.get("authorization")
    if not auth:
        return None
    parts = auth.split(maxsplit=1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip()


async def _decode_clerk_jwt(token: str, settings: Settings) -> dict:
    if not settings.clerk_jwks_url:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Clerk JWKS not configured",
        )
    header = jwt.get_unverified_header(token)
    kid = header.get("kid")
    if not kid:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token missing kid header")

    jwk_data = await _jwks_cache().get_key(settings.clerk_jwks_url, kid)
    if not jwk_data:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown signing key")

    public_key = jwt.algorithms.RSAAlgorithm.from_jwk(jwk_data)
    kwargs: dict = {
        "algorithms": ["RS256"],
        "options": {"verify_aud": bool(settings.clerk_audience)},
    }
    if settings.clerk_issuer:
        kwargs["issuer"] = settings.clerk_issuer
    if settings.clerk_audience:
        kwargs["audience"] = settings.clerk_audience
    return jwt.decode(token, public_key, **kwargs)


async def get_current_user(
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CurrentUser:
    token = _extract_bearer(request)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")

    user_row: User | None = None

    if settings.auth_dev_bypass and token.startswith("dev-"):
        email = token.removeprefix("dev-")
        result = await session.execute(select(User).where(User.email == email))
        user_row = result.scalar_one_or_none()
    else:
        try:
            claims = await _decode_clerk_jwt(token, settings)
        except jwt.PyJWTError as e:
            log.warning("jwt_decode_failed", error=str(e))
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from e
        clerk_user_id = claims.get("sub")
        if not clerk_user_id:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token missing sub")
        result = await session.execute(
            select(User).where(User.clerk_user_id == clerk_user_id)
        )
        user_row = result.scalar_one_or_none()

    if user_row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not provisioned")

    # Soft-deactivated users can't act (an org admin turned them off). 403 —
    # the credential is valid but access is revoked (mirrors inactive pilots).
    if not user_row.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account deactivated")

    await _touch_last_seen(session, user_row)

    role_value = user_row.role.value if hasattr(user_row.role, "value") else user_row.role
    user = CurrentUser(
        id=user_row.id,
        organization_id=user_row.organization_id,
        clerk_user_id=user_row.clerk_user_id,
        email=user_row.email,
        role=role_value,
        is_platform_staff=bool(user_row.is_platform_staff),
    )
    # Expose to ASGI middleware (e.g. AuditMiddleware) that runs after the
    # route handler has resolved its dependencies.
    request.state.user = user
    return user


@dataclass(frozen=True)
class CurrentPilot:
    """The authenticated marketplace pilot (Move #4 PR δ.1, auth Model A).

    Distinct from :class:`CurrentUser`: a pilot is platform-scoped (no
    ``organization_id``), so pilot endpoints depend on ``get_current_pilot``
    and never touch org-member queries.
    """
    id: UUID
    email: str
    name: str
    status: str


async def get_current_pilot(
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CurrentPilot:
    """Authenticate a marketplace pilot for the self-service portal.

    Mirrors :func:`get_current_user` but resolves a :class:`Pilot` (by
    ``clerk_user_id``) instead of a ``User`` — pilots are platform-scoped and
    have no org. Dev-bypass token form is ``dev-pilot-<email>`` (distinct from
    the user bypass ``dev-<email>`` so a user token can't authenticate as a
    pilot). Only ``active`` pilots may sign in; ``pending``/``inactive`` get 403.
    """
    token = _extract_bearer(request)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")

    pilot_row: Pilot | None = None

    if settings.auth_dev_bypass and token.startswith("dev-"):
        # Dev-bypass token. Only `dev-pilot-<email>` is a pilot credential;
        # any other `dev-` token (e.g. a `dev-<email>` user token) is not,
        # and must not fall through to the Clerk JWKS path.
        if not token.startswith("dev-pilot-"):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not a pilot token")
        email = token.removeprefix("dev-pilot-")
        result = await session.execute(select(Pilot).where(Pilot.email == email))
        pilot_row = result.scalar_one_or_none()
    else:
        try:
            claims = await _decode_clerk_jwt(token, settings)
        except jwt.PyJWTError as e:
            log.warning("pilot_jwt_decode_failed", error=str(e))
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from e
        clerk_user_id = claims.get("sub")
        if not clerk_user_id:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token missing sub")
        result = await session.execute(
            select(Pilot).where(Pilot.clerk_user_id == clerk_user_id)
        )
        pilot_row = result.scalar_one_or_none()

    if pilot_row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Pilot not provisioned")
    if pilot_row.status != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Pilot account not active")

    pilot = CurrentPilot(
        id=pilot_row.id,
        email=pilot_row.email,
        name=pilot_row.name,
        status=pilot_row.status,
    )
    request.state.pilot = pilot
    return pilot


def require_role(*allowed: str):
    """Dependency factory: enforce one of the given roles on the route.

    Checks ONLY `user.role` — a platform-staff caller whose own-org role isn't
    in `allowed` is rejected. Use `require_staff_or_role` for org-scoped writes
    that Terranova staff also perform on a customer's behalf."""

    async def _checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role")
        return user

    return _checker


def require_staff_or_role(*allowed: str):
    """Dependency factory: allow Terranova platform staff OR a caller whose
    own-org `role` is one of `allowed`.

    This is the gate for org-scoped DATA writes (sites, defects, inspections,
    assets, SCADA, org logo): a customer's own admin/analyst edits their data,
    and Terranova staff — who operate the platform and manage every tenant's
    data on the customer's behalf (e.g. setting a site centroid via the web) —
    must also pass. `viewer` is read-only on these.

    `field_tech` is read-only on these too, with ONE deliberate exception:
    `PATCH /defects/{id}` passes it in `allowed`, because closing out a
    dispatched job is the mobile app's entire purpose. That route narrows it
    further than this dependency can — assigned sites only, and status/notes
    only — via `visible_sites` + `writable_fields` on `defect_service.update`.
    Do not read this factory's allow-list as the whole gate for that route.

    The write is still org-scoped by the service layer, so staff access stays
    bounded to the record's own org (staff already read across all orgs)."""

    async def _checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.is_platform_staff or user.role in allowed:
            return user
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role")

    return _checker


async def _verify_service_signature(request: Request, settings: Settings) -> bool:
    """True iff the request carries a valid edge-ingest HMAC signature
    (ADR-0033 PR-4a).

    Verifies ``X-Terranova-Signature: sha256=<hex>`` — the header
    ``tnv.delivery.cmms.post_to_webhook`` already computes and sends on
    every POST (ADR-0033 D4) — over the *raw* request body, against
    ``settings.edge_ingest_shared_secret`` with a constant-time compare.

    Returns ``False`` (never raises) when the secret is unset, the header
    is missing, or the signature doesn't match. Every one of those cases
    is treated identically by the caller (`require_role_or_service`):
    "this wasn't a valid service call, try the human path next" — never
    "let it through unauthenticated."
    """
    secret = settings.edge_ingest_shared_secret
    if not secret:
        return False
    signature = request.headers.get("x-terranova-signature", "")
    if not signature:
        return False
    body = await request.body()
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"), body, hashlib.sha256
    ).hexdigest()
    # Compare as bytes, not str: `compare_digest` raises TypeError on a non-ASCII
    # str, and Starlette decodes headers as latin-1 so an attacker can put bytes
    # 0x80-0xFF in the header. Encoding sidesteps that so a garbage/binary
    # signature fails CLOSED (returns False -> falls through to the human path ->
    # 401) instead of 500ing. `expected` is pure ASCII hex; `signature` round-trips
    # its original bytes via latin-1 (every header char is 0-255).
    return hmac.compare_digest(expected.encode("utf-8"), signature.encode("latin-1"))


def require_role_or_service(*allowed: str):
    """Dependency factory for the edge->cloud ingest routes (ADR-0033
    PR-4a): accept EITHER a role-gated human/Bearer caller (identical to
    `require_role`) OR a validly HMAC-signed service call.

    Returns the `CurrentUser` for the human path. Returns `None` for an
    authenticated service call — a deliberate signal, not an absence of
    auth. The caller MUST treat `None` as "this is a trusted machine
    caller with no user row; resolve the target org from the URL's own
    `inspection_id`, never from a user" (see
    `defect_service.resolve_org_for_inspection`). An invalid/missing
    signature never itself grants `None` — it just falls through to (and,
    if that also fails, raises via) the ordinary human path, so a
    misconfigured or attacked service credential degrades to "no access,"
    never "no user, but let it through."

    A blank `settings.edge_ingest_shared_secret` disables the service-
    token branch entirely: every request falls through to the human path,
    so existing Bearer-only deployments are unaffected until an operator
    opts in.
    """

    async def _checker(
        request: Request,
        session: AsyncSession = Depends(get_db),
        settings: Settings = Depends(get_settings),
    ) -> CurrentUser | None:
        if await _verify_service_signature(request, settings):
            log.info("ingest_service_token_authenticated", path=request.url.path)
            return None
        user = await get_current_user(request, session, settings)
        if user.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role")
        return user

    return _checker


async def require_staff(
    user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    """Enforce Terranova platform staff — the cross-org oversight role.

    Used for endpoints that span tenants (quotes / leads, and future
    staff-only operations). This is deliberately NOT `require_role('admin')`:
    `admin` now means a customer's own org admin, so gating a cross-org
    endpoint on it would let one customer's admin read another tenant's
    data. Staff is a separate flag (`users.is_platform_staff`)."""
    if not user.is_platform_staff:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Platform staff only")
    return user
