"""Web-service container entrypoint: migrate the DB to head, then exec uvicorn.

Belt-and-suspenders for the pre-deploy migration. Render does NOT run the
Pre-Deploy Command through a shell, so a `a && b` pre-deploy command silently
drops `b` — which is how prod ran for weeks with migrations never applied while
still reporting "Pre-deploy complete!" (see render.yaml). Running the migration
HERE, in the runtime image where DATABASE_URL is reliably set and where
`python scripts/migrate.py` is known to work, guarantees the schema is at head
before the app serves its first request — regardless of whether the pre-deploy
step is configured correctly.

`migrate.py` is idempotent (alembic no-ops when already at head) and fail-loud:
if it can't reach the real DB it exits non-zero and we refuse to start, rather
than silently serving against an unmigrated database.

ONLY the web service uses this entrypoint (the Dockerfile CMD). The report
worker overrides the command via render.yaml `dockerCommand`, so it does NOT
run this and does NOT migrate — avoiding a two-service race on
`alembic upgrade head`.
"""
from __future__ import annotations

import os
import subprocess
import sys

# The uvicorn invocation the web service ran directly before this entrypoint
# existed. --loop asyncio (not uvloop): asyncpg's TLS handshake to Render's
# managed Postgres fails under uvloop (see the 2026-07-01 incident).
UVICORN_ARGV = [
    "uvicorn",
    "app.main:app",
    "--host",
    "0.0.0.0",
    "--port",
    "8000",
    "--loop",
    "asyncio",
]


def main() -> None:
    print("[start] running DB migration before boot…", flush=True)
    rc = subprocess.call([sys.executable, "scripts/migrate.py"])
    if rc != 0:
        print(
            f"[start] FATAL: migration exited {rc}; refusing to start the app "
            "(would otherwise serve against an unmigrated database).",
            file=sys.stderr,
            flush=True,
        )
        raise SystemExit(rc)

    print("[start] migration OK — starting uvicorn.", flush=True)
    # Replace this process with uvicorn so it becomes PID 1 and receives
    # SIGTERM directly for graceful shutdown.
    os.execvp(UVICORN_ARGV[0], UVICORN_ARGV)


if __name__ == "__main__":
    main()
