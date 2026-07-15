"""Seed an ISOLATED test org + site for the 2W Permian validation flight.

Idempotent / rerun-safe. Run from ``terranova/backend`` with DATABASE_URL
pointed at the LOCAL dev DB:

    export DATABASE_URL="postgresql+asyncpg://terranova:terranova@localhost:5432/terranova"
    ./.venv/Scripts/python.exe ../../scripts/seed_validation_tenant.py

Prints ORG_ID and SITE_ID. Feed SITE_ID to ``terranova-ingest --site-id``.
Nothing here is customer-facing; the org is a throwaway test tenant that keeps
real, unvalidated flight data out of any real customer portal.

Runbook: ``docs/scoping/r1-permian-validation-runbook-2026-07-14.md``.
"""
from __future__ import annotations

import asyncio

from sqlalchemy import select

from app.db.models import Organization, Site, VerticalType
from app.db.session import AsyncSessionLocal

ORG_SLUG = "permian-validation"
ORG_NAME = "Permian Validation (Test Tenant)"
SITE_NAME = "2W Permian Validation Site"

# Financial assumptions drive the ingestion loss math (FinancialAssumptions.from_site_settings).
# West-Texas utility-scale ballpark; tune later — only affects $-loss estimates, not detection.
SITE_SETTINGS = {
    "kwh_price_usd": 0.035,            # utility PPA-ish
    "sun_hours_per_day": 5.5,          # West Texas
    "module_replacement_cost_usd": 250.0,
    "truck_roll_cost_usd": 400.0,
}


async def main() -> None:
    async with AsyncSessionLocal() as s:
        org = (
            await s.execute(select(Organization).where(Organization.slug == ORG_SLUG))
        ).scalar_one_or_none()
        if org is None:
            org = Organization(name=ORG_NAME, slug=ORG_SLUG, settings={})
            s.add(org)
            await s.flush()
            print(f"created org {org.id}")
        else:
            print(f"reusing org {org.id}")

        site = (
            await s.execute(
                select(Site).where(
                    Site.organization_id == org.id, Site.name == SITE_NAME
                )
            )
        ).scalar_one_or_none()
        if site is None:
            site = Site(
                organization_id=org.id,
                name=SITE_NAME,
                vertical=VerticalType.SOLAR,
                location_text="Andrews County, TX (~32.1052, -102.5574)",
                capacity_mw=420,
                module_count=1_306_304,
                module_wp=400,
                settings=SITE_SETTINGS,
            )
            s.add(site)
            await s.flush()
            print(f"created site {site.id}")
        else:
            print(f"reusing site {site.id}")

        await s.commit()
        print("---")
        print(f"ORG_ID={org.id}")
        print(f"SITE_ID={site.id}")


if __name__ == "__main__":
    asyncio.run(main())
