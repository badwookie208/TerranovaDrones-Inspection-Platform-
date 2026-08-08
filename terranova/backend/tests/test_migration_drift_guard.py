"""The drift guard must be able to go RED.

⚠️ WHY THIS EXISTS. `scripts/check_migration_drift.py` (#578) is the check that
kept 0029, 0030 and 0031 honest — it is the reason a model change without a
matching migration cannot reach production. But nothing ever proved it could
FAIL. A guard that has only ever been observed passing is indistinguishable from
a guard that cannot fail: same green tick, no information. That is the exact
shape of the three drift-guards found passing vacuously in #462/#463/#464, and
of the isolation test that had been silently skipping until #581.

🔑 EVERY CHECK HERE RUNS AGAINST ITS OWN THROWAWAY DATABASE. The drift-detecting
cases need a schema that DISAGREES with the models, and building that by
mutating the shared test schema would leave the suite's own database wrong for
whatever ran next — a test that breaks the thing it is testing. The scratch
database is created, damaged, measured and dropped.
"""
from __future__ import annotations

import importlib.util
import os
import pathlib
import subprocess
import sys
from urllib.parse import urlparse

import asyncpg
import pytest
import pytest_asyncio

_DB_NAME = "terranova_drift_guard"
_BACKEND = pathlib.Path(__file__).resolve().parent.parent
_SCRIPT = _BACKEND / "scripts" / "check_migration_drift.py"


def _base_url() -> str:
    """⚠️ Falls back to DATABASE_URL, not just TEST_DATABASE_URL.

    `test_alembic_clean_db.py` keys only on TEST_DATABASE_URL and therefore
    SKIPS on a developer box that sets DATABASE_URL — which is how a test stops
    being run without anyone noticing (#581). This one runs wherever either is
    set, which in practice is everywhere, since conftest always sets one."""
    return os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL", "")


def _asyncpg(url: str) -> str:
    """asyncpg wants `postgres://`, not SQLAlchemy's `postgresql+asyncpg://`."""
    for prefix in ("postgresql+asyncpg://", "postgresql://"):
        if url.startswith(prefix):
            return "postgres://" + url[len(prefix):]
    return url


def _scratch_url() -> str:
    return urlparse(_base_url())._replace(path=f"/{_DB_NAME}").geturl()


def _admin_url() -> str:
    return urlparse(_asyncpg(_base_url()))._replace(path="/postgres").geturl()


async def _sql(url: str, *statements: str) -> None:
    conn = await asyncpg.connect(_asyncpg(url))
    try:
        for s in statements:
            await conn.execute(s)
    finally:
        await conn.close()


@pytest_asyncio.fixture(scope="module")
async def drift_db():
    """A throwaway database at `alembic upgrade head`, dropped afterwards."""
    if not _base_url():
        pytest.skip("no database URL configured")
    await _sql(_admin_url(),
               f'DROP DATABASE IF EXISTS "{_DB_NAME}"',
               f'CREATE DATABASE "{_DB_NAME}"')
    url = _scratch_url()
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(_BACKEND), capture_output=True, text=True,
        env={**os.environ, "DATABASE_URL": url, "ENV": "test"},
    )
    assert result.returncode == 0, (
        f"could not build the scratch schema:\n{result.stdout}\n{result.stderr}"
    )
    try:
        yield url
    finally:
        await _sql(_admin_url(), f'DROP DATABASE IF EXISTS "{_DB_NAME}"')


def _run_guard(url: str | None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    if url is not None:
        env["DATABASE_URL"] = url
    return subprocess.run(
        [sys.executable, str(_SCRIPT)],
        cwd=str(_BACKEND), capture_output=True, text=True, env=env,
    )


# --------------------------------------------------------------------------- #
# The zero case — without it, "always red" would pass every test below         #
# --------------------------------------------------------------------------- #


async def test_the_guard_is_green_on_a_schema_the_migrations_built(drift_db):
    r = _run_guard(drift_db)
    assert r.returncode == 0, f"{r.stdout}\n{r.stderr}"
    assert "no new drift" in r.stdout


# --------------------------------------------------------------------------- #
# ⭐ The cases that prove it can FAIL                                          #
# --------------------------------------------------------------------------- #


async def test_it_goes_red_when_a_column_the_models_declare_is_missing(drift_db):
    """The headline drift shape: someone adds a column to models.py and writes
    no migration. Production 500s on the first read; this is what stops it."""
    await _sql(drift_db, "ALTER TABLE organizations DROP COLUMN logo_url")
    try:
        r = _run_guard(drift_db)
        assert r.returncode == 1, f"the guard did not notice:\n{r.stdout}"
        assert "add_column:organizations.logo_url" in r.stderr, r.stderr
        assert "NEW DRIFT" in r.stderr
    finally:
        await _sql(drift_db,
                   "ALTER TABLE organizations ADD COLUMN logo_url VARCHAR(1024)")


async def test_it_goes_red_when_an_index_the_models_declare_is_missing(drift_db):
    """Indexes drift silently — nothing breaks, queries just get slow, and #579
    showed the models and the database disagreeing about them in both
    directions."""
    await _sql(drift_db, "DROP INDEX idx_invoices_org")
    try:
        r = _run_guard(drift_db)
        assert r.returncode == 1, f"the guard did not notice:\n{r.stdout}"
        assert "add_index:invoices.idx_invoices_org" in r.stderr, r.stderr
    finally:
        await _sql(drift_db,
                   "CREATE INDEX idx_invoices_org ON invoices (organization_id)")


async def test_it_goes_red_when_the_database_has_something_extra(drift_db):
    """The other direction: a migration created something the models never
    declared. #579 found 34 of these, and the fix is not always "drop it" — one
    was an index the models were simply missing."""
    await _sql(drift_db, "ALTER TABLE organizations ADD COLUMN stray_col INTEGER")
    try:
        r = _run_guard(drift_db)
        assert r.returncode == 1, f"the guard did not notice:\n{r.stdout}"
        assert "remove_column:organizations.stray_col" in r.stderr, r.stderr
    finally:
        await _sql(drift_db, "ALTER TABLE organizations DROP COLUMN stray_col")


async def test_the_scratch_schema_is_left_clean_between_cases(drift_db):
    """Each case above restores what it damaged. If one did not, this fails and
    names the leftover — otherwise a later case could pass for the wrong
    reason."""
    r = _run_guard(drift_db)
    assert r.returncode == 0, f"a previous case leaked drift:\n{r.stderr}"


# --------------------------------------------------------------------------- #
# The baseline is a debt ledger, in BOTH directions                            #
# --------------------------------------------------------------------------- #


def _guard_module():
    spec = importlib.util.spec_from_file_location("_drift_guard", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["_drift_guard"] = module
    spec.loader.exec_module(module)
    return module


def test_a_stale_baseline_entry_also_fails(drift_db, tmp_path, monkeypatch):
    """🔑 The script's own docstring promises this: "Drift that has been FIXED
    must be removed from the file, and this script fails if it is not: a
    baseline that only ever grows is how a guard stops guarding." Nothing
    checked that the promise was kept.

    Run in-process rather than as a subprocess because the baseline path is
    deliberately NOT configurable by environment — an env var that can point the
    guard at an empty file is a guard with an off switch."""
    module = _guard_module()
    stale = tmp_path / "drift_baseline.txt"
    stale.write_text(
        "# a difference that has since been fixed\n"
        "add_column:organizations.long_since_added\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(module, "BASELINE_PATH", stale)
    monkeypatch.setenv("DATABASE_URL", drift_db)

    assert module.main() == 1


def test_it_refuses_to_run_without_a_database_url():
    """Refusing beats silently comparing against a developer's local database
    and reporting whatever that happens to hold."""
    r = _run_guard(None)
    assert r.returncode == 2, f"{r.stdout}\n{r.stderr}"
    assert "DATABASE_URL is not set" in r.stderr


# --------------------------------------------------------------------------- #
# The baseline keys must stay stable — they are what the file is written in    #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "diff, expected",
    [
        (("add_column", None, "sites", type("C", (), {"name": "vertical"})()),
         ["add_column:sites.vertical"]),
        (("remove_column", None, "sites", type("C", (), {"name": "old"})()),
         ["remove_column:sites.old"]),
        (("modify_nullable", None, "sites", "name", {}, True, False),
         ["modify_nullable:sites.name"]),
    ],
)
def test_describe_produces_stable_greppable_keys(diff, expected):
    """`_describe` is what the baseline file is written in. If its output shifts,
    every baseline entry silently stops matching and the ledger reads as
    "everything fixed, everything new" at once."""
    assert _guard_module()._describe(diff) == expected
