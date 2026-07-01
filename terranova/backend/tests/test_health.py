"""Health-endpoint tests — A4 pilot-readiness.

A4 made /health DB-aware: a healthy DB returns 200, an unreachable
DB returns 503. Render's auto-recycle keys off this signal.
"""
from unittest.mock import patch

import pytest


async def test_health_returns_ok_when_db_reachable(client):
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_health_returns_503_when_db_unreachable(client):
    """Patch engine.connect to raise — simulates a dead DB connection
    or a network partition between the app instance and Postgres."""
    from app import main

    async def boom():
        raise ConnectionRefusedError("simulated DB outage")

    # Patching engine.connect itself with a side_effect that raises
    # on call (not when entering the context manager).
    class _BoomCtx:
        async def __aenter__(self):
            raise ConnectionRefusedError("simulated DB outage")
        async def __aexit__(self, *_):
            return False

    with patch.object(main, "engine") as mock_engine:
        mock_engine.connect.return_value = _BoomCtx()
        r = await client.get("/health")

    assert r.status_code == 503
    assert r.json() == {"status": "unhealthy", "reason": "db"}


async def test_health_returns_503_on_query_timeout(client):
    """A hung DB (query that never returns) must fail the probe within
    the 2s timeout, not hold the response indefinitely."""
    import asyncio

    from app import main

    class _HangCtx:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *_):
            return False
        async def execute(self, *_a, **_k):
            await asyncio.sleep(10)  # longer than the 2s timeout

    with patch.object(main, "engine") as mock_engine:
        mock_engine.connect.return_value = _HangCtx()
        r = await client.get("/health")

    assert r.status_code == 503
    assert r.json()["reason"] == "db"


async def test_lifespan_survives_db_error_at_startup():
    """The startup taxonomy check is best-effort: a DB error (missing
    table pre-migration, or a transient 'connection was closed in the
    middle of operation' blip during a deploy) must NOT crash the app
    boot, else uvicorn never binds a port and the deploy fails. Regression
    for the 2026-07-01 prod incident."""
    from sqlalchemy.exc import OperationalError

    from app import main

    class _BoomSession:
        async def __aenter__(self):
            raise OperationalError(
                "SELECT 1", {}, Exception("connection was closed in the middle of operation")
            )

        async def __aexit__(self, *_):
            return False

    with patch.object(main, "AsyncSessionLocal", return_value=_BoomSession()):
        # Must enter + exit the lifespan without propagating the error.
        async with main.lifespan(object()):
            pass
