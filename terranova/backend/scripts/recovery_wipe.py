"""Optional pre-deploy schema wipe — runs only when ALEMBIC_RECOVERY_WIPE=1.

The first prod deploy on Render hit a cascade of failures that left
orphan PG state (a `userrole` enum without a `users` table) which
trapped every subsequent deploy attempt in a `DuplicateObjectError`
loop. Migration-level recovery prologues didn't break the loop because
they ran inside alembic's transaction.

This script runs OUTSIDE alembic, OUTSIDE any transaction (asyncpg
single-statement execute() with autocommit). When the env var is set,
it drops the public schema entirely and recreates it with PostGIS.

To use during a recovery deploy:
  1. Render dashboard → backend service → Environment → set
     ALEMBIC_RECOVERY_WIPE = "1"
  2. Trigger a manual deploy.
  3. After the deploy succeeds, REMOVE the env var (or set to "0") so
     subsequent deploys don't wipe production data.

When the env var is unset / "0" / anything other than "1", this script
is a no-op and the deploy proceeds straight to `alembic upgrade head`.
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg


WIPE_STATEMENTS = [
    "DROP SCHEMA public CASCADE",
    "CREATE SCHEMA public",
    "CREATE EXTENSION IF NOT EXISTS postgis",
    "GRANT ALL ON SCHEMA public TO public",
]


def _to_asyncpg_url(url: str) -> str:
    if url.startswith("postgresql+asyncpg://"):
        return "postgres://" + url[len("postgresql+asyncpg://") :]
    if url.startswith("postgresql://"):
        return "postgres://" + url[len("postgresql://") :]
    return url


async def main() -> int:
    flag = os.environ.get("ALEMBIC_RECOVERY_WIPE", "").strip()
    if flag != "1":
        print(
            "ALEMBIC_RECOVERY_WIPE != '1' — skipping recovery wipe "
            "(set to '1' for a one-time first-deploy recovery)."
        )
        return 0

    url = os.environ.get("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL env var not set; cannot wipe.", file=sys.stderr)
        return 1

    url = _to_asyncpg_url(url)
    print("ALEMBIC_RECOVERY_WIPE=1 — wiping public schema...")
    conn = await asyncpg.connect(url)
    try:
        for stmt in WIPE_STATEMENTS:
            print(f"  {stmt}")
            await conn.execute(stmt)
        print("Recovery wipe complete. Proceeding to alembic upgrade head.")
        return 0
    finally:
        await conn.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
