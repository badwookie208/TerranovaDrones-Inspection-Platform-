"""The #589 counter must build its engine the way the app does.

🔴 IT DID NOT, AND IT FAILED ON ITS FIRST REAL RUN. The script read
``os.environ["DATABASE_URL"]`` and passed it straight to
``create_async_engine``. On Render that value arrives as a bare
``postgresql://…``, which SQLAlchemy resolves to the **psycopg2** dialect —
a driver this service does not install — so the counter died with::

    ModuleNotFoundError: No module named 'psycopg2'

⭐ The knowledge was never missing. ``Settings._normalize_to_asyncpg`` already
converts exactly this URL form, and its docstring names this exact failure. The
defect was a SECOND copy of the connection logic that could not benefit from the
first — the "when one place derives a value and another copies it, the copy will
drift" shape.

⚠️ And the script had never been RUN. It shipped in #589 as a read-only counter
whose entire purpose is to be executed against production, and the first
execution was the first test. A script that is only ever read is not verified.
"""
from __future__ import annotations

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings

RENDER_FORM = "postgresql://u:p@dpg-example-a/dbname"


def _settings(url: str) -> Settings:
    return Settings(database_url=url)


def test_the_render_url_form_normalises_to_asyncpg():
    """Render supplies no driver suffix; asyncpg must be selected anyway."""
    assert _settings(RENDER_FORM).database_url.startswith("postgresql+asyncpg://")


def test_the_engine_the_counter_builds_uses_asyncpg_not_psycopg2():
    """⭐ THE REGRESSION PIN, asserted on the DIALECT rather than the string —
    the string could be right while the engine still resolved elsewhere."""
    s = _settings(RENDER_FORM)
    engine = create_async_engine(
        s.database_url, connect_args=s.db_connect_args, poolclass=NullPool
    )
    assert engine.dialect.driver == "asyncpg"
    assert engine.dialect.name == "postgresql"


def test_the_old_path_really_did_fail():
    """🔴 GUARDS THE GUARD. If a bare `postgresql://` ever stopped selecting
    psycopg2, the tests above would still pass while asserting nothing about the
    bug they exist for. This reproduces the production traceback exactly."""
    with pytest.raises(ModuleNotFoundError, match="psycopg2"):
        create_async_engine(RENDER_FORM)


def test_remote_urls_carry_the_tls_context():
    """Render's managed PG requires TLS, and asyncpg IGNORES libpq's
    `?sslmode=`, so it cannot be expressed in the URL — it has to arrive via
    connect_args. A counter that omitted it would fail to connect at all."""
    assert "ssl" in _settings(RENDER_FORM).db_connect_args


def test_loopback_stays_plaintext():
    """Local dev and CI must not be forced through TLS."""
    assert _settings("postgresql://u:p@localhost:5432/db").db_connect_args == {}
