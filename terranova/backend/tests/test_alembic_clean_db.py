"""Smoke test: `alembic upgrade head` succeeds against a freshly-
provisioned PG database with no orphan state.

**Why this exists**: backend tests use `Base.metadata.create_all`
(per `conftest.py::setup_database`) so they don't exercise alembic
migrations at all. That's why migration 0001's enum double-create
bug (real fix in #203) shipped to prod — there was no CI signal
that `alembic upgrade head` against a clean DB would fail.

This test creates a separate DB (`terranova_alembic_smoke`), runs
`alembic upgrade head` into it via subprocess (the same path
Render's preDeployCommand uses), and verifies the critical tables
exist. Dropped on teardown so the next run is fully clean.

Skipped when `TEST_DATABASE_URL` is unset (e.g. local dev without
Postgres). CI's backend shard sets it and runs.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import asyncpg
import pytest


_SMOKE_DB_NAME = "terranova_alembic_smoke"

# Tables that must exist after migrations 0001-0007 apply. Augmented
# inline alongside any future migration that adds a top-level table.
_CRITICAL_TABLES = frozenset({
    "organizations",
    "users",
    "sites",
    "assets",
    "inspections",
    "defect_types",
    "defects",
    "reports",
    "audit_log",
    "alembic_version",
})


def _admin_url() -> str:
    """Connection string for the `postgres` maintenance DB.

    Built from `TEST_DATABASE_URL` by swapping the path to
    `/postgres` and the dialect to bare `postgres://` (asyncpg's
    native scheme — it doesn't accept the SQLAlchemy `+asyncpg`
    suffix). Returns "" when the env var isn't set.
    """
    main = os.environ.get("TEST_DATABASE_URL", "")
    if not main:
        return ""
    if main.startswith("postgresql+asyncpg://"):
        main = "postgresql://" + main[len("postgresql+asyncpg://"):]
    if main.startswith("postgresql://"):
        main = "postgres://" + main[len("postgresql://"):]
    parsed = urlparse(main)
    return parsed._replace(path="/postgres").geturl()


def _smoke_db_url() -> str:
    """The DATABASE_URL alembic will see (asyncpg dialect, smoke DB)."""
    main = os.environ.get("TEST_DATABASE_URL", "")
    parsed = urlparse(main)
    return parsed._replace(path=f"/{_SMOKE_DB_NAME}").geturl()


async def _create_smoke_db() -> None:
    admin = _admin_url()
    if not admin:
        return
    conn = await asyncpg.connect(admin)
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{_SMOKE_DB_NAME}"')
        await conn.execute(f'CREATE DATABASE "{_SMOKE_DB_NAME}"')
    finally:
        await conn.close()


async def _drop_smoke_db() -> None:
    admin = _admin_url()
    if not admin:
        return
    conn = await asyncpg.connect(admin)
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{_SMOKE_DB_NAME}"')
    finally:
        await conn.close()


async def _list_tables() -> set[str]:
    url = _smoke_db_url()
    # asyncpg wants postgres:// not postgresql+asyncpg://
    if url.startswith("postgresql+asyncpg://"):
        url = "postgresql://" + url[len("postgresql+asyncpg://"):]
    if url.startswith("postgresql://"):
        url = "postgres://" + url[len("postgresql://"):]
    conn = await asyncpg.connect(url)
    try:
        rows = await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        )
        return {r["tablename"] for r in rows}
    finally:
        await conn.close()


async def _count_solar_defect_types() -> int:
    url = _smoke_db_url()
    if url.startswith("postgresql+asyncpg://"):
        url = "postgresql://" + url[len("postgresql+asyncpg://"):]
    if url.startswith("postgresql://"):
        url = "postgres://" + url[len("postgresql://"):]
    conn = await asyncpg.connect(url)
    try:
        return await conn.fetchval(
            "SELECT COUNT(*) FROM defect_types WHERE vertical = 'solar'"
        )
    finally:
        await conn.close()


@pytest.fixture
def smoke_db_url():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL not set; skipping alembic smoke")
    asyncio.run(_create_smoke_db())
    try:
        yield _smoke_db_url()
    finally:
        asyncio.run(_drop_smoke_db())


def test_alembic_upgrade_head_against_clean_db(smoke_db_url: str) -> None:
    """`alembic upgrade head` succeeds end-to-end on an empty DB.

    Catches: enum double-create (the #203 bug), missing migration FK
    ordering, partial-state DDL that committed outside an alembic
    transaction, anything else that would make `alembic upgrade
    head` fail when run against a fresh database.
    """
    env = os.environ.copy()
    env["DATABASE_URL"] = smoke_db_url
    env["ENV"] = "test"

    backend_dir = Path(__file__).resolve().parent.parent
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        env=env,
        capture_output=True,
        text=True,
        cwd=backend_dir,
        timeout=60,
    )
    assert result.returncode == 0, (
        f"alembic upgrade head failed (rc={result.returncode}).\n\n"
        f"=== stdout ===\n{result.stdout}\n\n"
        f"=== stderr ===\n{result.stderr}"
    )

    tables = asyncio.run(_list_tables())
    missing = _CRITICAL_TABLES - tables
    assert not missing, (
        f"alembic completed but produced an incomplete schema. "
        f"Missing tables: {sorted(missing)}. "
        f"Present tables: {sorted(tables)}."
    )

    # The seed migrations MUST have populated the solar taxonomy.
    #
    # ⛔ THE EXPECTED COUNT IS DERIVED, NOT TYPED. It used to be the literal
    # 15, with a comment telling the next author to update it by hand -- and
    # #0033 duly broke it. A number a human has to maintain in a second place
    # fails on the first change and teaches people to edit the assertion
    # instead of reading it.
    #
    # This is NOT circular. It still proves alembic RAN and inserted what the
    # migrations declare: a migration that declares eight codes and inserts
    # none still fails here.
    expected = len(_declared_solar_codes())
    solar_count = asyncio.run(_count_solar_defect_types())
    assert solar_count == expected, (
        f"alembic produced {solar_count} solar defect_types rows, but the "
        f"seed migrations declare {expected} distinct codes"
    )



def _declared_solar_codes() -> set:
    """Distinct `defect_types.code` values every seeding migration declares.

    Discovered by scanning, not by listing the files: a hardcoded pair missed
    #0008 when this was first written. Read with `ast.literal_eval`, which
    cannot execute the migration.
    """
    import ast

    versions = Path(__file__).resolve().parent.parent / "alembic" / "versions"
    codes: set = set()
    seen = 0
    for path in sorted(versions.glob("0*.py")):
        src = path.read_text(encoding="utf-8")
        if "defect_types" not in src:
            continue
        found: set = set()
        for node in ast.parse(src).body:
            if not isinstance(node, ast.Assign):
                continue
            try:
                val = ast.literal_eval(node.value)
            except (ValueError, TypeError, SyntaxError):
                continue
            if (isinstance(val, list) and val
                    and all(isinstance(r, (tuple, list)) and r
                            and isinstance(r[0], str) for r in val)):
                found |= {r[0] for r in val}
        if found:
            seen += 1
            codes |= found
    # ⛔ The control: an empty scan would make the assertion above compare
    # 0 == 0 and pass on a database with no taxonomy at all.
    assert seen >= 3 and len(codes) >= 19, (seen, sorted(codes))
    return codes


def test_alembic_upgrade_head_is_idempotent(smoke_db_url: str) -> None:
    """Running `alembic upgrade head` twice in a row is a no-op the
    second time. Catches any migration that has side effects outside
    its `upgrade()` body."""
    env = os.environ.copy()
    env["DATABASE_URL"] = smoke_db_url
    env["ENV"] = "test"
    backend_dir = Path(__file__).resolve().parent.parent

    # First run: real upgrade.
    first = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        env=env, capture_output=True, text=True,
        cwd=backend_dir, timeout=60,
    )
    assert first.returncode == 0, f"first run failed: {first.stderr}"

    # Second run: should report nothing to do.
    second = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        env=env, capture_output=True, text=True,
        cwd=backend_dir, timeout=60,
    )
    assert second.returncode == 0, (
        f"idempotent re-run failed (rc={second.returncode}).\n"
        f"stdout: {second.stdout}\nstderr: {second.stderr}"
    )
