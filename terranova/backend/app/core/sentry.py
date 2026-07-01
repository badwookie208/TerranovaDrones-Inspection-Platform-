"""Sentry initialization. Called once at module import time from app.main."""
from __future__ import annotations

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)


def init_sentry() -> None:
    settings = get_settings()
    if not settings.sentry_dsn:
        return
    try:
        import sentry_sdk
        from sentry_sdk.integrations.asyncpg import AsyncPGIntegration
        from sentry_sdk.integrations.fastapi import FastApiIntegration
        from sentry_sdk.integrations.starlette import StarletteIntegration
    except ImportError:
        log.warning("sentry_sdk_not_installed_skipping_init")
        return

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.env,
        # 10% transaction sampling — adjust per traffic in prod.
        traces_sample_rate=0.1 if settings.env in ("prod", "staging") else 1.0,
        # PII is currently just email; Clerk owns identity. Keep off until
        # legal review.
        send_default_pii=False,
        integrations=[
            FastApiIntegration(),
            StarletteIntegration(),
        ],
        # Disable the auto-enabled asyncpg integration. sentry-sdk patches
        # asyncpg's connect path whenever asyncpg is importable, and that
        # wrapper mangles asyncpg's SSL negotiation against Render's managed
        # Postgres — the SSL attempt is dropped ("connection was closed in the
        # middle of operation") and the plaintext fallback is rejected
        # ("SSL/TLS required"), so every runtime connection fails. alembic
        # (no Sentry) connects fine, which is how we isolated this. We lose
        # DB-query spans in Sentry; error capture + request tracing stay.
        # 2026-07-01 prod incident.
        disabled_integrations=[AsyncPGIntegration()],
    )
    log.info("sentry_initialized", env=settings.env)
