"""Bootstrap the prod schema by skipping alembic and going straight
to Base.metadata.create_all.

Use ONLY for a one-time first-deploy escape hatch when alembic
migrations are stuck (e.g. the 0001_initial.py enum double-create
bug surfaced during the first prod deploy: it explicitly calls
`user_role_enum.create()` then references the same enum in
`op.create_table("users", ...)`, and SQLAlchemy's table-create
handler tries to auto-create the enum AGAIN, failing because it
was just created).

This script:
  1. Wipes the public schema (DROP CASCADE).
  2. Recreates with PostGIS.
  3. Runs Base.metadata.create_all — gets the same schema as
     migrations 0001-0007 would produce, via the SQLAlchemy models.
  4. Stamps alembic_version at head ('0007') so future deploys'
     `alembic upgrade head` is a no-op.
  5. Seeds the solar defect_types taxonomy (what migration 0002
     does — required for any inspection/defect work later).

Usage in Render shell:
    python scripts/bootstrap_schema.py

When migration 0001's double-create bug is properly fixed in a
later PR, this script can be deleted.
"""
from __future__ import annotations

import asyncio
import sys
from uuid import uuid4

from sqlalchemy import text

from app.db.models import Base, DefectType, VerticalType
from app.db.session import AsyncSessionLocal, engine


# Mirrors migration 0002_seed_solar_defects.py's solar codes.
SOLAR_DEFECT_TYPES = [
    ("hotspot_single", "Single-cell hotspot", "62446-3 §6.2.1", 2),
    ("hotspot_multi", "Multi-cell hotspot cluster", "62446-3 §6.2.2", 4),
    ("bypass_diode", "Bypass diode failure", "62446-3 §6.3", 4),
    ("string_outage", "String outage", "62446-3 §6.4", 5),
    ("pid", "Potential induced degradation", "62446-3 §6.5", 3),
    ("cell_crack", "Cell crack", "62446-3 §6.7", 3),
    ("soiling", "Soiling", "62446-3 §6.6", 2),
    ("vegetation", "Vegetation shading", None, 3),
    ("junction_box", "Junction box failure", "62446-3 §6.8", 4),
    ("disconnected", "Disconnected module", "62446-3 §6.4", 5),
    ("none_detected", "No defect detected", None, 1),
]


async def main() -> int:
    print("== bootstrap_schema.py ==")
    print("Wiping public schema + recreating with PostGIS...")
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.execute(text("CREATE EXTENSION postgis"))
        await conn.execute(text("GRANT ALL ON SCHEMA public TO public"))
        print("  schema reset OK.")

        print("Creating tables via Base.metadata.create_all...")
        await conn.run_sync(Base.metadata.create_all)
        print("  tables created OK.")

        print("Stamping alembic_version at head ('0007')...")
        await conn.execute(text(
            "CREATE TABLE IF NOT EXISTS alembic_version "
            "(version_num VARCHAR(32) NOT NULL PRIMARY KEY)"
        ))
        await conn.execute(text(
            "INSERT INTO alembic_version (version_num) VALUES ('0007') "
            "ON CONFLICT DO NOTHING"
        ))
        print("  alembic_version set to 0007.")

    print("Seeding solar defect_types taxonomy...")
    async with AsyncSessionLocal() as session:
        for code, display, iec, sev in SOLAR_DEFECT_TYPES:
            session.add(DefectType(
                id=uuid4(),
                vertical=VerticalType.SOLAR,
                code=code,
                display_name=display,
                iec_reference=iec,
                default_severity=sev,
            ))
        await session.commit()
    print(f"  seeded {len(SOLAR_DEFECT_TYPES)} solar defect types.")

    print("\n== bootstrap complete ==")
    print("Next steps:")
    print("  1. Confirm tables exist:  python -c \"import asyncio; "
          "from sqlalchemy import text; from app.db.session import engine; "
          "asyncio.run(engine.connect().__aenter__().__aexit__.__call__(None,None,None))\"")
    print("  2. Sign up via frontend; Clerk webhook will provision user.")
    print("  3. Future deploys' `alembic upgrade head` is now a no-op.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
