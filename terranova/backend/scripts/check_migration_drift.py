from __future__ import annotations

"""Fail CI when the models and the migrations disagree in a NEW way.

🔴 WHY THIS EXISTS. Nothing compared the two, and they had drifted 34 ways over
29 migrations before anyone looked. The reason it went unseen is structural: the
test suite builds its schema with ``Base.metadata.create_all``, so tests run
against exactly what the models declare, while production runs the migrations
and gets something else. **The tests and production have different schemas, and
nothing had ever compared them.** A model change with no migration therefore
passes every test and 500s on deploy — the class this guard exists to catch.

🔑 WHY A BASELINE RATHER THAN A CLEAN CHECK. The 34 existing differences are
real (23 of them are ``TIMESTAMP`` columns where the model declares
``DateTime(timezone=True)``), and fixing them means ``ALTER COLUMN TYPE`` on a
live production database — a table rewrite on audit logs and inspection records
that deserves its own PR, window and rollback plan. Blocking every unrelated PR
until then would just teach everyone to ignore a permanently-red check. So the
known differences are written down in ``drift_baseline.txt``, and this fails on
anything that is not in it.

⚠️ THE BASELINE IS NOT AN IGNORE LIST — IT IS A DEBT LEDGER. Drift that has been
FIXED must be removed from the file, and this script fails if it is not: a
baseline that only ever grows is how a guard stops guarding. Both directions are
errors, and both name exactly which entries moved.
"""

import asyncio
import os
import sys
from pathlib import Path

BASELINE_PATH = Path(__file__).resolve().parent.parent / "alembic" / "drift_baseline.txt"


def _describe(diff) -> list[str]:
    """One stable, greppable line per difference.

    Alembic's raw diffs are nested tuples containing live SQLAlchemy objects
    whose ``repr`` includes memory addresses — useless as a baseline key. This
    reduces each to ``<op>:<table>.<column>``, which is stable across runs and
    readable in a diff.
    """
    # A list means "several ops on one table/column"; recurse.
    if isinstance(diff, list):
        out: list[str] = []
        for item in diff:
            out.extend(_describe(item))
        return out
    if not isinstance(diff, tuple) or not diff:
        return [str(diff)]

    op = diff[0]
    if op in ("add_table", "remove_table"):
        return [f"{op}:{diff[1].name}"]
    if op in ("add_index", "remove_index"):
        return [f"{op}:{diff[1].table.name}.{diff[1].name}"]
    if op in ("add_constraint", "remove_constraint"):
        return [f"{op}:{getattr(diff[1].table, 'name', '?')}.{diff[1].name}"]
    if op in ("add_column", "remove_column"):
        return [f"{op}:{diff[2]}.{diff[3].name}"]
    if op.startswith("modify_"):
        # (op, schema, table, column, kwargs, old, new)
        return [f"{op}:{diff[2]}.{diff[3]}"]
    return [f"{op}:{diff[1:]}"]


async def _collect() -> list[str]:
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from app.core.config import get_settings
    from app.db.autogen_filters import include_object
    from app.db.models import Base
    from sqlalchemy.ext.asyncio import create_async_engine



    engine = create_async_engine(get_settings().database_url)
    try:
        async with engine.connect() as connection:
            def _compare(sync_conn):
                context = MigrationContext.configure(
                    sync_conn, opts={"include_object": include_object},
                )
                return compare_metadata(context, Base.metadata)

            raw = await connection.run_sync(_compare)
    finally:
        await engine.dispose()

    found: list[str] = []
    for diff in raw:
        found.extend(_describe(diff))
    return sorted(set(found))


def main() -> int:
    if not os.environ.get("DATABASE_URL"):
        print("check_migration_drift: DATABASE_URL is not set; refusing to run "
              "against the default local URL.", file=sys.stderr)
        return 2

    found = set(asyncio.run(_collect()))
    baseline = {
        line.strip()
        for line in BASELINE_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }

    new = sorted(found - baseline)
    fixed = sorted(baseline - found)

    print(f"migration drift: {len(found)} difference(s) found, "
          f"{len(baseline)} in the baseline")

    if new:
        print("\nNEW DRIFT — the models and the migrations disagree about "
              "something that was previously consistent:", file=sys.stderr)
        for item in new:
            print(f"  + {item}", file=sys.stderr)
        print("\nThe models were changed without a matching migration, or a "
              "migration was written that does not produce what the models "
              "declare. Generate one:\n"
              "    alembic revision --autogenerate -m '<what changed>'\n"
              "and read it before committing — autogenerate is a draft, not an "
              "answer.", file=sys.stderr)

    if fixed:
        print("\nBASELINE IS STALE — these differences no longer exist:",
              file=sys.stderr)
        for item in fixed:
            print(f"  - {item}", file=sys.stderr)
        print(f"\nRemove them from {BASELINE_PATH.name}. The baseline is a debt "
              "ledger, not an ignore list: one that only ever grows is how a "
              "guard stops guarding.", file=sys.stderr)

    if new or fixed:
        return 1
    print("no new drift.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
