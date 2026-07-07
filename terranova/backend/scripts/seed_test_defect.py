"""One-off: seed a test inspection + a few geolocated defects on a site so the
mobile field app has pins to exercise (tap-to-detail → Navigate → Mark-resolved
→ Add-photo). NOT for automated use — run manually in the Render shell:

    python scripts/seed_test_defect.py

Idempotency: this ADDS data every run (a new inspection + defects), so run it
once. Targets the site named below; override with SITE_NAME env.
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime

from sqlalchemy import func, select

from app.db.models import (
    Defect,
    DefectStatus,
    DefectType,
    Inspection,
    InspectionStatus,
    Site,
    VerticalType,
)
from app.db.session import AsyncSessionLocal

SITE_NAME = os.environ.get("SITE_NAME", "Test Solar Site")

# Placed relative to the site centroid (deg offsets ≈ tens–hundreds of metres).
# (d_lat, d_lng, severity, ΔT °C, recommended action)
DEFECTS = [
    (0.0000, 0.0000, 5, 24.5, "Critical hotspot — isolate string and replace module."),
    (0.0012, 0.0008, 3, 12.0, "Moderate hotspot — schedule module inspection."),
    (-0.0009, 0.0011, 2, 6.5, "Minor soiling — clean and re-measure."),
]


async def main() -> int:
    async with AsyncSessionLocal() as s:
        row = (
            await s.execute(
                select(
                    Site.id,
                    Site.organization_id,
                    func.ST_Y(Site.centroid),
                    func.ST_X(Site.centroid),
                ).where(Site.name == SITE_NAME)
            )
        ).first()
        if row is None:
            print(f"No site named {SITE_NAME!r}. Create it (with coordinates) first.")
            return 1
        site_id, _org_id, lat, lng = row
        if lat is None or lng is None:
            lat, lng = 31.9, -102.1
            print(f"Site has no centroid; placing defects at fallback {lat},{lng}.")

        dtype = (
            await s.execute(
                select(DefectType).where(DefectType.vertical == VerticalType.SOLAR).limit(1)
            )
        ).scalar_one_or_none()
        if dtype is None:
            print("No solar defect types seeded — cannot create defects.")
            return 1

        insp = Inspection(
            site_id=site_id,
            inspection_date=datetime.now(UTC),
            status=InspectionStatus.PROCESSED,
            inspection_type="routine",
            pilot_name="Test Seeder",
        )
        s.add(insp)
        await s.flush()

        for d_lat, d_lng, sev, dtemp, action in DEFECTS:
            s.add(
                Defect(
                    inspection_id=insp.id,
                    defect_type_id=dtype.id,
                    severity=sev,
                    status=DefectStatus.NEW,
                    location=f"SRID=4326;POINT({lng + d_lng} {lat + d_lat})",
                    delta_temp_c=dtemp,
                    recommended_action=action,
                    affected_module_count=1,
                )
            )

        await s.commit()
        print(
            f"Seeded inspection {insp.id} with {len(DEFECTS)} defects on "
            f"{SITE_NAME} near {lat},{lng}. Pull-to-refresh the mobile app."
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
