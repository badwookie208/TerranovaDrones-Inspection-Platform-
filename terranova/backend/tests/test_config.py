"""Settings validators."""
from __future__ import annotations

import ssl

import pytest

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
