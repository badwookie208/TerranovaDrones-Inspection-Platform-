"""Reset the public schema, failing FAST and LOUDLY on lock contention.

⚠️ WHY THIS IS NOT TWO LINES INLINE IN conftest. `DROP SCHEMA public CASCADE`
needs an exclusive lock on everything in the schema. Any other connection to the
same database — a second pytest run, a psql left open, a stray IDE data viewer —
blocks it. Postgres waits forever by default, so the suite would sit at zero
output, no error, no progress: indistinguishable from a slow first test or a
hung fixture.

That cost two false diagnoses in one session on 2026-08-08. Both times the real
cause was a *second pytest run against the same database*, and both times the
first guess was wrong (stale locks, then a hung migration) because a hang says
nothing about what is holding you.

So: bound the wait, and when it expires, say who is holding it. The failure
names the other backends and the fix, because the fix is nearly always "give
each concurrent run its own database".

This lives in its own module rather than in conftest so it can be tested — see
`tests/test_db_reset.py`. A guard whose failure path has never run is not a
guard.
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

#: How long to wait for the exclusive lock before giving up. Long enough to ride
#: out a fixture teardown that is genuinely mid-flight, short enough that a human
#: watching the suite gets an answer instead of a blank terminal.
LOCK_TIMEOUT = "15s"


class SchemaResetBlocked(RuntimeError):
    """The public schema could not be reset because something else holds a lock."""


async def _other_backends(conn) -> list[str]:
    """One readable line per OTHER connection to this database.

    ⚠️ CALLED BEFORE THE DROP, NOT AFTER IT. A lock timeout aborts the
    transaction, so a query issued afterwards on the same connection fails with
    "current transaction is aborted" — the diagnosis would come back empty every
    single time, and the first version of this module did exactly that until a
    test drove the failure path. Whatever is going to block the DROP is already
    connected before it starts, so the snapshot is taken up front.
    """
    rows = (
        await conn.execute(
            text(
                """
                SELECT pid, state, application_name,
                       left(coalesce(query, ''), 120) AS query
                  FROM pg_stat_activity
                 WHERE datname = current_database()
                   AND pid <> pg_backend_pid()
                 ORDER BY pid
                """
            )
        )
    ).fetchall()
    return [
        f"    pid {r.pid}  {r.state or '?'}  "
        f"{r.application_name or '(no application_name)'}  {r.query!r}"
        for r in rows
    ]


async def reset_public_schema(conn) -> None:
    """DROP + CREATE the public schema, or raise `SchemaResetBlocked`.

    Takes an open connection so the caller owns the transaction; `SET` applies
    to this session, and the connection is discarded afterwards (NullPool).
    """
    await conn.execute(text(f"SET lock_timeout = '{LOCK_TIMEOUT}'"))
    others = await _other_backends(conn)
    try:
        await conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
    except DBAPIError as exc:
        # 55P03 lock_not_available — the timeout above fired. Anything else is a
        # real error and must keep its own traceback: translating every DBAPIError
        # into "something holds a lock" would turn a genuine schema fault into a
        # confident wrong diagnosis, which is worse than the hang this replaced.
        if getattr(exc.orig, "sqlstate", None) != "55P03":
            raise
        raise SchemaResetBlocked(
            f"Could not reset the test schema: something else held a lock on "
            f"this database for more than {LOCK_TIMEOUT}.\n\n"
            "This is almost always a SECOND TEST RUN against the SAME database. "
            "Give each concurrent run its own, e.g.\n"
            "    DATABASE_URL=postgresql+asyncpg://.../terranova_test_<slug>\n\n"
            + (
                "Other connections to this database when the reset started:\n"
                + "\n".join(others)
                if others
                else "Nothing else was connected when the reset started, so the "
                "blocker arrived during the attempt — check for a run that "
                "starts alongside this one."
            )
        ) from exc
    await conn.execute(text("CREATE SCHEMA public"))
