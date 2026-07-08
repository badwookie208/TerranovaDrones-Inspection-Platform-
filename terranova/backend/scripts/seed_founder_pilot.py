"""One-off: seed the founder as pilot #1 in the managed-flight marketplace.

Phase 1 of Move #4 launches N=1 — the founder (Part 107, 10-yr solar/thermal)
is the only pilot; requests route to him. Run manually in the Render shell:

    python scripts/seed_founder_pilot.py

Override the defaults with env vars before running:

    FOUNDER_PILOT_NAME, FOUNDER_PILOT_EMAIL,
    FOUNDER_PILOT_LAT, FOUNDER_PILOT_LNG,   # home base
    FOUNDER_PILOT_RADIUS_KM,                # how far he'll travel
    FOUNDER_PILOT_SUBSTATION               # "true" if substation-cleared

Idempotent: keyed on email — re-running updates the existing row rather than
inserting a duplicate. See docs/scoping/competitive-managed-services-tier-2026-06-28.md.
"""
from __future__ import annotations

import asyncio
import os

from sqlalchemy import select

from app.db.models import Pilot
from app.db.session import AsyncSessionLocal

NAME = os.environ.get("FOUNDER_PILOT_NAME", "TerranovaDrones (founder)")
EMAIL = os.environ.get("FOUNDER_PILOT_EMAIL", "founder@terranovadronesplatform.com")
# Default home base: Permian basin, West Texas (edit to the real home region).
LAT = float(os.environ.get("FOUNDER_PILOT_LAT", "31.9"))
LNG = float(os.environ.get("FOUNDER_PILOT_LNG", "-102.1"))
RADIUS_KM = float(os.environ.get("FOUNDER_PILOT_RADIUS_KM", "500"))
SUBSTATION = os.environ.get("FOUNDER_PILOT_SUBSTATION", "true").lower() == "true"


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

        if existing is None:
            s.add(pilot)
        await s.commit()

        verb = "updated" if existing else "seeded"
        print(f"{verb} founder pilot: {NAME} <{EMAIL}> @ ({LAT},{LNG}) r={RADIUS_KM}km")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
