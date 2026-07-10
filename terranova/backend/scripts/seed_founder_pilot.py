"""One-off: seed the founder as pilot #1 in the managed-flight marketplace,
and link his Clerk identity so he can sign into the pilot self-service portal.

Phase 1 of Move #4 launches N=1 — the founder (Part 107, 10-yr solar/thermal)
is the only pilot; requests route to him. Run manually in the Render shell:

    python scripts/seed_founder_pilot.py

Override the defaults with env vars before running:

    FOUNDER_PILOT_NAME, FOUNDER_PILOT_EMAIL,
    FOUNDER_PILOT_LAT, FOUNDER_PILOT_LNG,   # home base
    FOUNDER_PILOT_RADIUS_KM,                # how far he'll travel
    FOUNDER_PILOT_SUBSTATION               # "true" if substation-cleared

Portal login (Move #4 PR δ): the portal authenticates via `get_current_pilot`,
which matches `pilots.clerk_user_id` against the signed-in Clerk subject. This
script links that automatically — by default it reads the founder's existing
Clerk id from the `users` row with the same email (his one Clerk account maps
to both his staff User and his Pilot, per auth Model A). Override the linkage:

    FOUNDER_USER_EMAIL          # user row to copy the clerk_user_id FROM
                                # (default: FOUNDER_PILOT_EMAIL)
    FOUNDER_PILOT_CLERK_USER_ID # set the clerk_user_id verbatim (skips lookup)

If no Clerk id can be resolved the pilot is still seeded, but the script warns
that portal login won't work until it's linked (re-run once the user exists).
Idempotent: keyed on email — re-running updates the existing row rather than
inserting a duplicate. See docs/scoping/competitive-managed-services-tier-2026-06-28.md.
"""
from __future__ import annotations

import asyncio
import os

from sqlalchemy import select

from app.db.models import Pilot, User
from app.db.session import AsyncSessionLocal

NAME = os.environ.get("FOUNDER_PILOT_NAME", "TerranovaDrones (founder)")
EMAIL = os.environ.get("FOUNDER_PILOT_EMAIL", "founder@terranovadronesplatform.com")
# Default home base: Permian basin, West Texas (edit to the real home region).
LAT = float(os.environ.get("FOUNDER_PILOT_LAT", "31.9"))
LNG = float(os.environ.get("FOUNDER_PILOT_LNG", "-102.1"))
RADIUS_KM = float(os.environ.get("FOUNDER_PILOT_RADIUS_KM", "500"))
SUBSTATION = os.environ.get("FOUNDER_PILOT_SUBSTATION", "true").lower() == "true"
# Portal-login linkage (PR δ).
CLERK_USER_ID = os.environ.get("FOUNDER_PILOT_CLERK_USER_ID")
USER_EMAIL = os.environ.get("FOUNDER_USER_EMAIL", EMAIL)


async def _resolve_clerk_user_id(s) -> tuple[str | None, str]:
    """Return (clerk_user_id, how) — verbatim from env, else from the User row
    with USER_EMAIL, else (None, reason)."""
    if CLERK_USER_ID:
        return CLERK_USER_ID, "FOUNDER_PILOT_CLERK_USER_ID env"
    user = (
        await s.execute(select(User).where(User.email == USER_EMAIL))
    ).scalar_one_or_none()
    if user is None:
        return None, f"no users row with email {USER_EMAIL!r}"
    return user.clerk_user_id, f"users row {USER_EMAIL!r}"


async def _print_link_candidates(s) -> None:
    """When the link can't be resolved, list the users rows the founder could
    link to — so the operator can copy the right FOUNDER_USER_EMAIL instead of
    guessing. Platform-staff accounts first (the founder is staff), then a few
    others as a fallback. Only accounts WITH a clerk_user_id can be linked."""
    staff = (
        await s.execute(
            select(User)
            .where(User.is_platform_staff.is_(True), User.clerk_user_id.isnot(None))
            .order_by(User.email)
        )
    ).scalars().all()
    others = (
        await s.execute(
            select(User)
            .where(User.is_platform_staff.is_(False), User.clerk_user_id.isnot(None))
            .order_by(User.email)
            .limit(10)
        )
    ).scalars().all()

    if not staff and not others:
        print("  (no users rows with a clerk_user_id exist yet — sign into the "
              "web app once as the founder, then re-run this script.)")
        return

    print("  Candidate accounts to link — re-run with FOUNDER_USER_EMAIL set to one:")
    if staff:
        print("    platform staff (most likely the founder):")
        for u in staff:
            print(f"      FOUNDER_USER_EMAIL={u.email!r}")
    if others:
        print("    other accounts:")
        for u in others:
            print(f"      FOUNDER_USER_EMAIL={u.email!r}")


async def main() -> int:
    async with AsyncSessionLocal() as s:
        existing = (
            await s.execute(select(Pilot).where(Pilot.email == EMAIL))
        ).scalar_one_or_none()

        pilot = existing or Pilot(email=EMAIL)
        pilot.name = NAME
        pilot.credential_level = "part107_ir_insured"
        pilot.certifications = ["ITC-L1"]
        pilot.home_location = f"SRID=4326;POINT({LNG} {LAT})"
        pilot.service_radius_km = RADIUS_KM
        pilot.accepts_substation = SUBSTATION
        pilot.status = "active"

        clerk_id, how = await _resolve_clerk_user_id(s)
        if clerk_id:
            pilot.clerk_user_id = clerk_id

        if existing is None:
            s.add(pilot)
        await s.commit()

        verb = "updated" if existing else "seeded"
        print(f"{verb} founder pilot: {NAME} <{EMAIL}> @ ({LAT},{LNG}) r={RADIUS_KM}km")
        if clerk_id:
            print(f"  portal login LINKED — clerk_user_id from {how}")
        else:
            print(
                f"  WARNING: portal login NOT linked ({how}). The pilot is "
                f"active but can't sign into /pilots until clerk_user_id is set."
            )
            await _print_link_candidates(s)
            print(
                "  (or pass FOUNDER_PILOT_CLERK_USER_ID=user_xxx verbatim from "
                "the Clerk dashboard.)"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
