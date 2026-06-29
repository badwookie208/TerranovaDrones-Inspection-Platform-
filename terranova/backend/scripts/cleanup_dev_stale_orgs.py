"""One-shot prod-DB cleanup: consolidate dev-test orgs/users + clear test data.

Background: between first prod deploy (2026-06-26) and Clerk-prod cutover
(2026-06-28), early signups against the pk_test_ Clerk tier seeded two
Organization rows + two User rows + one test Site in prod. The webhook
idempotency fix (#229, 2026-06-29) rebound the founder's User row to the
pk_live clerk_user_id but didn't address the multi-org nondeterminism
that `_resolve_default_org` warned about.

Picks a single canonical org (the older one, slug
`terranovadrones-internal-1782493019255505942`), moves the founder user
into it, drops the test pdfinteractive user + the test site + the audit
trail under the keeper org for a clean slate, and finally drops the
empty newer org. End state: 1 org, 1 user (admin), 0 sites, 0 audit rows.

Wrapped in a single asyncpg transaction with post-mutation assertions.
Any deviation from expected end state raises AssertionError; the
context manager rolls the whole transaction back. Prod DB is untouched
on assertion failure.

To use:
  Render dashboard -> terranova-backend service -> Shell tab ->
  `python scripts/cleanup_dev_stale_orgs.py`

This script is a one-shot, NOT intended to ship long-term. Plan to
remove in a follow-up PR after the cleanup is verified.
"""
from __future__ import annotations

import asyncio
import os

import asyncpg


KEEPER_ID = "277805c6-0ead-47c1-9b21-d08c4927082d"
KEEPER_SLUG = "terranovadrones-internal-1782493019255505942"
DROP_ID = "e077b3ca-6ee0-418f-98b5-ab359d2e226b"
KEEP_USER_EMAIL = "badwookie_208@hotmail.com"
DROP_USER_EMAIL = "pdfinteractive@gmail.com"


async def main() -> None:
    url = os.environ["DATABASE_URL"].replace("+asyncpg", "")
    conn = await asyncpg.connect(url)
    try:
        async with conn.transaction():
            moved = await conn.execute(
                "UPDATE users SET organization_id=$1 "
                "WHERE email=$2 AND organization_id=$3",
                KEEPER_ID, KEEP_USER_EMAIL, DROP_ID,
            )
            print(f"[1] moved {KEEP_USER_EMAIL}: {moved}")

            sites_deleted = await conn.execute(
                "DELETE FROM sites WHERE organization_id=$1", KEEPER_ID
            )
            print(f"[2] deleted sites under keeper (cascades to "
                  f"assets/inspections/defects/reports): {sites_deleted}")

            audit_deleted = await conn.execute(
                "DELETE FROM audit_log WHERE organization_id=$1", KEEPER_ID
            )
            print(f"[3] deleted audit_log under keeper: {audit_deleted}")

            pdf_deleted = await conn.execute(
                "DELETE FROM users WHERE email=$1", DROP_USER_EMAIL
            )
            print(f"[4] deleted {DROP_USER_EMAIL}: {pdf_deleted}")

            drop_users = await conn.fetchval(
                "SELECT COUNT(*) FROM users WHERE organization_id=$1", DROP_ID
            )
            drop_sites = await conn.fetchval(
                "SELECT COUNT(*) FROM sites WHERE organization_id=$1", DROP_ID
            )
            drop_audit = await conn.fetchval(
                "SELECT COUNT(*) FROM audit_log WHERE organization_id=$1", DROP_ID
            )
            assert drop_users == 0, f"drop-org still has {drop_users} users"
            assert drop_sites == 0, f"drop-org still has {drop_sites} sites"
            assert drop_audit == 0, f"drop-org still has {drop_audit} audit rows"

            org_deleted = await conn.execute(
                "DELETE FROM organizations WHERE id=$1", DROP_ID
            )
            print(f"[5] deleted drop org: {org_deleted}")

            total_orgs = await conn.fetchval("SELECT COUNT(*) FROM organizations")
            total_users = await conn.fetchval("SELECT COUNT(*) FROM users")
            total_sites = await conn.fetchval("SELECT COUNT(*) FROM sites")
            total_audit = await conn.fetchval("SELECT COUNT(*) FROM audit_log")
            print(f"\n[FINAL] orgs={total_orgs} users={total_users} "
                  f"sites={total_sites} audit_log={total_audit}")
            assert total_orgs == 1, f"expected 1 org, got {total_orgs}"
            assert total_users == 1, f"expected 1 user, got {total_users}"
            assert total_sites == 0, f"expected 0 sites, got {total_sites}"
            assert total_audit == 0, f"expected 0 audit rows, got {total_audit}"

            keeper_row = await conn.fetchrow(
                "SELECT id::text AS id, slug FROM organizations"
            )
            assert keeper_row["id"] == KEEPER_ID, (
                f"wrong org survived: {keeper_row}"
            )
            assert keeper_row["slug"] == KEEPER_SLUG

            user_row = await conn.fetchrow(
                "SELECT email, organization_id::text AS oid FROM users"
            )
            assert user_row["email"] == KEEP_USER_EMAIL
            assert user_row["oid"] == KEEPER_ID
            print(f"[FINAL] surviving org slug={keeper_row['slug']!r}")
            print(f"[FINAL] surviving user email={user_row['email']!r} "
                  f"org_id={user_row['oid']}")
            print("\nAll assertions passed - committing.")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
