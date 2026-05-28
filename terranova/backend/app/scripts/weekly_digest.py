"""CLI: run the weekly digest dispatcher once.

Invoke from an external cron / Kubernetes CronJob / systemd timer:

    # Friday 14:00 UTC
    0 14 * * 5  /opt/terranova/.venv/bin/python -m app.scripts.weekly_digest

In dev: leaving SMTP_HOST blank routes through LogMailer, which writes each
rendered email to the structured log instead of delivering. Useful for
visually confirming the digest output before wiring real SMTP.
"""
from __future__ import annotations

import asyncio
import sys

from app.core.logging import configure_logging, get_logger
from app.db.session import AsyncSessionLocal
from app.services.weekly_digest import run_weekly_digest

log = get_logger(__name__)


async def _main() -> int:
    configure_logging()
    async with AsyncSessionLocal() as session:
        result = await run_weekly_digest(session)
    print(
        f"Weekly digest done — orgs={result.orgs_processed} "
        f"emails={result.emails_sent} "
        f"skipped_no_admins={result.orgs_skipped_no_admins}"
    )
    return 0


def main() -> int:
    return asyncio.run(_main())


if __name__ == "__main__":
    sys.exit(main())
