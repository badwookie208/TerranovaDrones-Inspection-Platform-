"""One-off: mark a user as Terranova platform staff (cross-org oversight).

PR 3 of the customer-org-hierarchy arc introduces `users.is_platform_staff`
(default False). Staff read across ALL customer orgs and are the only role
permitted on the cross-org quotes / leads endpoints. After deploy, promote
the founder (and any Terranova team members) by email:

    python scripts/seed_platform_staff.py

Override the target via env var before running:

    PLATFORM_STAFF_EMAIL   # defaults to the founder account

Idempotent: keyed on email — sets is_platform_staff=True on the matching
user row. Exits non-zero (without changes) if no user has that email, so a
typo can't silently no-op. See
docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from __future__ import annotations

import asyncio
import os

from sqlalchemy import select

from app.db.models import User
from app.db.session import AsyncSessionLocal

EMAIL = os.environ.get(
    "PLATFORM_STAFF_EMAIL", "founder@terranovadronesplatform.com"
)


async def main() -> int:
    async with AsyncSessionLocal() as s:
        user = (
            await s.execute(select(User).where(User.email == EMAIL))
        ).scalar_one_or_none()
        if user is None:
            print(f"ERROR: no user found with email {EMAIL!r} — nothing changed")
            return 1
        if user.is_platform_staff:
            print(f"already platform staff: {EMAIL}")
            return 0
        user.is_platform_staff = True
        await s.commit()
        print(f"granted platform staff: {EMAIL} (user_id={user.id})")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
