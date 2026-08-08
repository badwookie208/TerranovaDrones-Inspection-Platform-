"""The schema reset must fail fast and say who is blocking it.

⚠️ WHAT THIS REPLACES. `DROP SCHEMA public CASCADE` in conftest waited forever
for its exclusive lock. When a second pytest run shared the database, the suite
sat at zero output — no error, no progress — which is indistinguishable from a
slow first test or a hung fixture. That cost two false diagnoses in one session
(2026-08-08): first "stale locks", then "a hung migration", both wrong, because
a hang carries no information about what is holding you.

🔑 THE FAILURE PATH IS THE WHOLE POINT, so it is what these tests drive. Every
case here runs against its own throwaway database — deliberately holding a lock
on the suite's real database to prove a timeout would wedge the very run doing
the proving.
"""
from __future__ import annotations

import os
import time
from urllib.parse import urlparse

import asyncpg
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from tests.db_reset import SchemaResetBlocked, reset_public_schema

_DB_NAME = "terranova_lock_probe"


def _base_url() -> str:
    return os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL", "")


def _pg(url: str) -> str:
    for prefix in ("postgresql+asyncpg://", "postgresql://"):
        if url.startswith(prefix):
            return "postgres://" + url[len(prefix):]
    return url


def _scratch_url() -> str:
    return urlparse(_base_url())._replace(path=f"/{_DB_NAME}").geturl()


def _admin_url() -> str:
    return urlparse(_pg(_base_url()))._replace(path="/postgres").geturl()


@pytest_asyncio.fixture
async def probe_db():
    """A throwaway database with one table to lock, dropped afterwards."""
    if not _base_url():
        pytest.skip("no database URL configured")
    admin = await asyncpg.connect(_admin_url())
    try:
        await admin.execute(f'DROP DATABASE IF EXISTS "{_DB_NAME}" WITH (FORCE)')
        await admin.execute(f'CREATE DATABASE "{_DB_NAME}"')
    finally:
        await admin.close()

    url = _scratch_url()
    conn = await asyncpg.connect(_pg(url))
    try:
        await conn.execute("CREATE TABLE held (id int)")
    finally:
        await conn.close()

    try:
        yield url
    finally:
        admin = await asyncpg.connect(_admin_url())
        try:
            await admin.execute(f'DROP DATABASE IF EXISTS "{_DB_NAME}" WITH (FORCE)')
        finally:
            await admin.close()


async def _reset(url: str) -> None:
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await reset_public_schema(conn)
    finally:
        await engine.dispose()


# --------------------------------------------------------------------------- #
# The zero case — without it, "always raise" would pass every test below       #
# --------------------------------------------------------------------------- #


async def test_it_resets_the_schema_when_nothing_holds_a_lock(probe_db):
    await _reset(probe_db)

    conn = await asyncpg.connect(_pg(probe_db))
    try:
        assert await conn.fetchval(
            "SELECT count(*) FROM information_schema.schemata "
            "WHERE schema_name = 'public'"
        ) == 1, "the schema was dropped and not recreated"
        assert await conn.fetchval(
            "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"
        ) == 0, "the reset did not actually drop anything"
    finally:
        await conn.close()


# --------------------------------------------------------------------------- #
# ⭐ The failure path — the reason this module exists                          #
# --------------------------------------------------------------------------- #


async def test_it_fails_fast_instead_of_hanging(probe_db, monkeypatch):
    """Before this, the call blocked forever and the suite printed nothing."""
    monkeypatch.setattr("tests.db_reset.LOCK_TIMEOUT", "300ms")

    holder = await asyncpg.connect(_pg(probe_db))
    try:
        tx = holder.transaction()
        await tx.start()
        await holder.execute("LOCK TABLE held IN ACCESS EXCLUSIVE MODE")

        started = time.monotonic()
        with pytest.raises(SchemaResetBlocked):
            await _reset(probe_db)
        elapsed = time.monotonic() - started

        # The point is bounded, not instant. Generous enough not to flake on a
        # loaded CI box, tight enough that an unbounded wait cannot pass.
        assert elapsed < 20, f"took {elapsed:.1f}s — the wait is not bounded"

        await tx.rollback()
    finally:
        await holder.close()


async def test_the_failure_names_the_blocking_connection(probe_db, monkeypatch):
    """🔑 A timeout that only says "timed out" reproduces the original problem
    one step later: you still do not know who to kill. Both wrong guesses on
    2026-08-08 would have been skipped by this message."""
    monkeypatch.setattr("tests.db_reset.LOCK_TIMEOUT", "300ms")

    holder = await asyncpg.connect(
        _pg(probe_db), server_settings={"application_name": "the_other_pytest_run"}
    )
    try:
        tx = holder.transaction()
        await tx.start()
        await holder.execute("LOCK TABLE held IN ACCESS EXCLUSIVE MODE")

        with pytest.raises(SchemaResetBlocked) as exc:
            await _reset(probe_db)
        message = str(exc.value)

        assert "the_other_pytest_run" in message, message
        assert "pid " in message, message
        # And the remedy, because it is nearly always the same one.
        assert "own" in message and "DATABASE_URL" in message, message

        await tx.rollback()
    finally:
        await holder.close()


# --------------------------------------------------------------------------- #
# Anything that is NOT lock contention must keep its own traceback             #
# --------------------------------------------------------------------------- #


class _FakeConn:
    """Fails the DROP with a chosen SQLSTATE. A real non-lock failure is awkward
    to provoke and would prove less: what is under test is the branch that
    decides whether to translate the error or re-raise it."""

    def __init__(self, sqlstate: str):
        self._sqlstate = sqlstate
        self.statements: list[str] = []

    async def execute(self, clause):
        sql = str(clause)
        self.statements.append(sql)
        if "DROP SCHEMA" in sql:
            orig = Exception("boom")
            orig.sqlstate = self._sqlstate
            raise DBAPIError("DROP SCHEMA", None, orig)
        return _FakeResult()


class _FakeResult:
    @staticmethod
    def fetchall() -> list:
        return []


async def test_a_lock_timeout_is_translated():
    conn = _FakeConn("55P03")
    with pytest.raises(SchemaResetBlocked):
        await reset_public_schema(conn)


async def test_any_other_database_error_is_re_raised_untouched():
    """⚠️ Swallowing every DBAPIError here would turn a genuine schema fault into
    "something else holds a lock" — a confident, wrong diagnosis, which is worse
    than the hang this module replaced."""
    conn = _FakeConn("42501")  # insufficient_privilege
    with pytest.raises(DBAPIError):
        await reset_public_schema(conn)


async def test_the_lock_timeout_is_actually_set():
    """Guards the guard: without the SET, Postgres waits forever and every test
    above still passes, because they drive the translation logic rather than the
    timeout itself."""
    conn = _FakeConn("55P03")
    with pytest.raises(SchemaResetBlocked):
        await reset_public_schema(conn)
    assert any("lock_timeout" in s for s in conn.statements), conn.statements
