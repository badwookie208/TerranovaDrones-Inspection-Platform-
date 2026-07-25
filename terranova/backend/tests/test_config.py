"""Settings validators."""
from __future__ import annotations

import ssl

import pytest
from pydantic import ValidationError

from app.core.config import Settings


@pytest.mark.parametrize(
    "raw, expected",
    [
        # Already-asyncpg — pass through unchanged.
        (
            "postgresql+asyncpg://u:p@h:5432/d",
            "postgresql+asyncpg://u:p@h:5432/d",
        ),
        # Render's managed-PG connectionString shape — must get rewritten.
        (
            "postgresql://u:p@h:5432/d",
            "postgresql+asyncpg://u:p@h:5432/d",
        ),
        # Heroku-style alias — also rewritten.
        (
            "postgres://u:p@h:5432/d",
            "postgresql+asyncpg://u:p@h:5432/d",
        ),
        # Explicit non-default driver — pass through (operator knows best).
        (
            "postgresql+psycopg://u:p@h:5432/d",
            "postgresql+psycopg://u:p@h:5432/d",
        ),
    ],
)
def test_database_url_normalizes_to_asyncpg(raw, expected, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", raw)
    s = Settings()
    assert s.database_url == expected


@pytest.mark.parametrize(
    "raw",
    [
        # Render internal host — TLS required by the managed server.
        "postgresql://terranova:pw@dpg-abc123-a/terranova",
        # Render external host.
        "postgresql://terranova:pw@dpg-abc123-a.oregon-postgres.render.com/terranova",
    ],
)
def test_db_connect_args_enables_tls_for_remote(raw, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", raw)
    args = Settings().db_connect_args
    # asyncpg connects in plaintext without an explicit ssl arg and
    # ignores ?sslmode=; a context (encrypt, no cert verification) is
    # what satisfies Render's "SSL/TLS required".
    assert isinstance(args.get("ssl"), ssl.SSLContext)
    assert args["ssl"].check_hostname is False
    assert args["ssl"].verify_mode == ssl.CERT_NONE


@pytest.mark.parametrize(
    "raw",
    [
        "postgresql+asyncpg://terranova:terranova@localhost:5432/terranova",
        "postgresql://terranova:terranova@127.0.0.1:5432/terranova",
    ],
)
def test_db_connect_args_empty_for_loopback(raw, monkeypatch):
    # Local dev / tests / docker-compose PG connect without TLS.
    monkeypatch.setenv("DATABASE_URL", raw)
    assert Settings().db_connect_args == {}


# --------------------------------------------------------------------------- #
# Prod/staging fail-closed auth guard                                          #
#                                                                              #
# A blank CLERK_WEBHOOK_SIGNING_SECRET makes verify_signature skip svix checks #
# (unauthenticated org/membership writes); AUTH_DEV_BYPASS=true accepts        #
# unsigned dev tokens. Both are fine locally, an open door in prod — the boot  #
# must abort loudly rather than serve traffic with verification disabled.      #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("env", ["prod", "staging"])
def test_prod_boot_requires_webhook_secret(env, monkeypatch):
    monkeypatch.setenv("ENV", env)
    monkeypatch.setenv("CLERK_WEBHOOK_SIGNING_SECRET", "")
    monkeypatch.setenv("AUTH_DEV_BYPASS", "false")
    with pytest.raises(ValidationError, match="CLERK_WEBHOOK_SIGNING_SECRET"):
        Settings()


@pytest.mark.parametrize("env", ["prod", "staging"])
def test_prod_boot_rejects_auth_dev_bypass(env, monkeypatch):
    monkeypatch.setenv("ENV", env)
    monkeypatch.setenv("CLERK_WEBHOOK_SIGNING_SECRET", "whsec_present")
    monkeypatch.setenv("AUTH_DEV_BYPASS", "true")
    with pytest.raises(ValidationError, match="AUTH_DEV_BYPASS"):
        Settings()


@pytest.mark.parametrize("env", ["prod", "staging"])
def test_prod_boot_ok_with_controls_in_place(env, monkeypatch):
    monkeypatch.setenv("ENV", env)
    monkeypatch.setenv("CLERK_WEBHOOK_SIGNING_SECRET", "whsec_present")
    monkeypatch.setenv("AUTH_DEV_BYPASS", "false")
    s = Settings()  # must NOT raise
    assert s.env == env
    assert s.clerk_webhook_signing_secret == "whsec_present"
    assert s.auth_dev_bypass is False


@pytest.mark.parametrize("env", ["local", "dev", "test"])
def test_non_prod_allows_blank_secret_and_bypass(env, monkeypatch):
    # The guard must fire ONLY in prod/staging — local/dev/test keep the
    # blank-secret + dev-bypass conveniences the suite itself relies on.
    monkeypatch.setenv("ENV", env)
    monkeypatch.setenv("CLERK_WEBHOOK_SIGNING_SECRET", "")
    monkeypatch.setenv("AUTH_DEV_BYPASS", "true")
    s = Settings()  # must NOT raise
    assert s.clerk_webhook_signing_secret == ""
    assert s.auth_dev_bypass is True
