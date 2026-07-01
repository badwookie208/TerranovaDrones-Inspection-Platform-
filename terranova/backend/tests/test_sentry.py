"""Sentry init — pins the asyncpg integration OFF.

Regression guard for the 2026-07-01 prod incident: sentry-sdk auto-patches
asyncpg's connect path, which mangles SSL negotiation against Render's
managed Postgres and makes every runtime DB connection fail. We must keep
the AsyncPG integration disabled.
"""
from unittest.mock import MagicMock

from app.core import sentry


def test_asyncpg_integration_stays_disabled(monkeypatch):
    fake_settings = MagicMock()
    fake_settings.sentry_dsn = "https://examplePublicKey@o0.ingest.sentry.io/0"
    fake_settings.env = "prod"
    monkeypatch.setattr(sentry, "get_settings", lambda: fake_settings)

    captured: dict = {}
    monkeypatch.setattr("sentry_sdk.init", lambda **kw: captured.update(kw))

    sentry.init_sentry()

    from sentry_sdk.integrations.asyncpg import AsyncPGIntegration

    disabled = captured.get("disabled_integrations", [])
    assert any(isinstance(i, AsyncPGIntegration) for i in disabled), (
        "AsyncPG integration must stay disabled — it breaks Render Postgres "
        "SSL negotiation (2026-07-01 prod incident)."
    )


def test_init_sentry_noop_without_dsn(monkeypatch):
    fake_settings = MagicMock()
    fake_settings.sentry_dsn = ""
    monkeypatch.setattr(sentry, "get_settings", lambda: fake_settings)

    called = {"init": False}
    monkeypatch.setattr("sentry_sdk.init", lambda **kw: called.update(init=True))

    sentry.init_sentry()
    assert called["init"] is False
