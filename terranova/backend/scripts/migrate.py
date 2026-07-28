"""Observable, fail-loud DB migration for the pre-deploy step.

Replaces a bare `alembic upgrade head` in render.yaml's preDeployCommand. The
bare command silently no-op'd for weeks — prod drifted 8 migrations behind and
started 500ing (`sites.contractor_id` missing) with nothing in the deploy log.
This wrapper makes the step debuggable:

  * logs the exact target DB (host + name, password redacted) so the deploy log
    shows WHERE it migrated,
  * refuses to run if the URL resolved to the localhost fallback (which means
    DATABASE_URL was not provided) instead of migrating the wrong database,
  * prints the current revision before + after, and lets Alembic's own
    "Running upgrade …" lines through.

Run from the backend root (same cwd as alembic.ini):
    python scripts/migrate.py
"""

from __future__ import annotations

import sys

from alembic.config import Config

from alembic import command
from app.core.config import get_settings
from app.core.db_url import is_local_fallback, redact_db_url


def main() -> int:
    settings = get_settings()

    # Pre-deploy gate for the API service: abort the deploy before a
    # misconfigured API can serve, rather than letting it come up with webhook
    # signature verification disabled. Only the web service runs this script
    # (`preDeployCommand`), so it cannot affect the report worker.
    try:
        settings.assert_webhook_signing_configured()
    except ValueError as exc:
        print(f"[migrate] FATAL: {exc}", file=sys.stderr, flush=True)
        return 2

    url = settings.database_url
    print(f"[migrate] target DB: {redact_db_url(url)}", flush=True)

    if is_local_fallback(url):
        print(
            "[migrate] FATAL: DATABASE_URL is not set — it resolved to the "
            "localhost default. Refusing to migrate (this is how prod silently "
            "drifted). Set DATABASE_URL on the service and redeploy.",
            file=sys.stderr,
            flush=True,
        )
        return 2

    cfg = Config("alembic.ini")
    print("[migrate] current revision before upgrade:", flush=True)
    command.current(cfg)
    print("[migrate] running: alembic upgrade head", flush=True)
    command.upgrade(cfg, "head")
    print("[migrate] current revision after upgrade:", flush=True)
    command.current(cfg)
    print("[migrate] done.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
