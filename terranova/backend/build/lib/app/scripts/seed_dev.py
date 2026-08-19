"""Seed dev dataset.

Idempotent-ish: if an org with slug `terranova-demo` exists, it's deleted and
recreated. Run after `alembic upgrade head`.

    docker-compose exec backend python -m app.scripts.seed_dev
"""
from __future__ import annotations

import asyncio
import random
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select

from app.db.models import (
    Asset,
    AssetType,
    Defect,
    DefectStatus,
    DefectType as DefectTypeModel,
    Inspection,
    InspectionStatus,
    Organization,
    Site,
    User,
    UserRole,
    VerticalType,
)
from app.db.session import AsyncSessionLocal


async def seed() -> None:
    async with AsyncSessionLocal() as s:
        existing = await s.execute(
            select(Organization).where(Organization.slug == "terranova-demo")
        )
        old = existing.scalar_one_or_none()
        if old:
            print("Removing existing demo org (cascade)...")
            await s.delete(old)
            await s.commit()

        print("Creating organization + users...")
        org = Organization(
            name="Terranova Demo",
            slug="terranova-demo",
            settings={
                "kwh_price_usd": 0.05,
                "sun_hours_per_day": 5.0,
                "module_replacement_cost_usd": 300,
                "truck_roll_cost_usd": 1200,
            },
        )
        s.add(org)
        await s.flush()

        s.add_all(
            [
                User(
                    organization_id=org.id,
                    clerk_user_id="user_clerk_dev_admin",
                    email="admin@terranova.dev",
                    full_name="Demo Admin",
                    role=UserRole.ADMIN,
                ),
                User(
                    organization_id=org.id,
                    clerk_user_id="user_clerk_dev_analyst",
                    email="analyst@terranova.dev",
                    full_name="Demo Analyst",
                    role=UserRole.ANALYST,
                ),
            ]
        )

        print("Creating site...")
        site = Site(
            organization_id=org.id,
            name="420MW Demo Site",
            vertical=VerticalType.SOLAR,
            location_text="Nevada Desert (synthetic)",
            centroid="SRID=4326;POINT(-115.5 36.0)",
            capacity_mw=420.0,
            commissioned_date=datetime(2022, 6, 1, tzinfo=timezone.utc),
            module_count=8064,
            module_wp=400,
            settings={"kwh_price_usd": 0.05, "sun_hours_per_day": 5.0},
        )
        s.add(site)
        await s.flush()

        print("Building asset tree (4 inv × 6 cb × 12 str × 28 mod = 8064 modules)...")
        # Synthetic grid layout — each module occupies one cell of a 112×72 grid
        # centered on the site centroid. Hierarchy → grid position:
        #   inverter i (0..3): col-block (i%2), row-block (i//2)         (each 56 cols × 36 rows)
        #   combiner  cb (0..5): col-sub (cb%2), row-sub (cb//2)         (each 28 cols × 12 rows)
        #   string    st (0..11): one row within the combiner            (1 row × 28 cols)
        #   module    m (0..27): one cell along that row
        # Total: 2*56=112 cols, 2*36=72 rows = 8064 cells.
        GRID_COLS, GRID_ROWS = 112, 72
        # Real-world module footprint ≈ 2.5 m × 1.5 m. At lat 36°N:
        #   1 m latitude ≈ 9e-6 deg
        #   1 m longitude ≈ 1.11e-5 deg (cos(36°) × 1/111000)
        MOD_W_DEG = 2.5 * 1.11e-5
        MOD_H_DEG = 1.5 * 9e-6
        SITE_LNG, SITE_LAT = -115.5, 36.0
        ORIGIN_LNG = SITE_LNG - (GRID_COLS / 2) * MOD_W_DEG  # top-left
        ORIGIN_LAT = SITE_LAT + (GRID_ROWS / 2) * MOD_H_DEG

        def _pt(col_center: float, row_center: float) -> str:
            """EWKT POINT for a (col, row) fractional cell index."""
            lng = ORIGIN_LNG + col_center * MOD_W_DEG
            lat = ORIGIN_LAT - row_center * MOD_H_DEG
            return f"SRID=4326;POINT({lng} {lat})"

        modules: list[Asset] = []
        for i in range(4):
            inv_col_block = i % 2
            inv_row_block = i // 2
            inv_id = uuid4()
            s.add(
                Asset(
                    id=inv_id,
                    site_id=site.id,
                    asset_type=AssetType.INVERTER,
                    name=f"INV{i+1}",
                    external_id=f"INV{i+1}",
                    geometry=_pt(
                        inv_col_block * 56 + 28,
                        inv_row_block * 36 + 18,
                    ),
                    metadata_json={"capacity_kw": 1250},
                )
            )
            for cb in range(6):
                cb_col_sub = cb % 2
                cb_row_sub = cb // 2
                cb_id = uuid4()
                s.add(
                    Asset(
                        id=cb_id,
                        site_id=site.id,
                        parent_id=inv_id,
                        asset_type=AssetType.COMBINER,
                        name=f"INV{i+1}-CB{cb+1}",
                        external_id=f"INV{i+1}-CB{cb+1}",
                        geometry=_pt(
                            inv_col_block * 56 + cb_col_sub * 28 + 14,
                            inv_row_block * 36 + cb_row_sub * 12 + 6,
                        ),
                    )
                )
                for st in range(12):
                    st_id = uuid4()
                    s.add(
                        Asset(
                            id=st_id,
                            site_id=site.id,
                            parent_id=cb_id,
                            asset_type=AssetType.STRING,
                            name=f"INV{i+1}-CB{cb+1}-S{st+1}",
                            external_id=f"INV{i+1}-CB{cb+1}-S{st+1}",
                            geometry=_pt(
                                inv_col_block * 56 + cb_col_sub * 28 + 14,
                                inv_row_block * 36 + cb_row_sub * 12 + st + 0.5,
                            ),
                        )
                    )
                    for m in range(28):
                        m_id = uuid4()
                        col = inv_col_block * 56 + cb_col_sub * 28 + m
                        row = inv_row_block * 36 + cb_row_sub * 12 + st
                        mod = Asset(
                            id=m_id,
                            site_id=site.id,
                            parent_id=st_id,
                            asset_type=AssetType.MODULE,
                            name=f"INV{i+1}-CB{cb+1}-S{st+1}-M{m+1}",
                            external_id=f"INV{i+1}-CB{cb+1}-S{st+1}-M{m+1}",
                            geometry=_pt(col + 0.5, row + 0.5),
                            metadata_json={"wp": 400},
                        )
                        s.add(mod)
                        modules.append(mod)
            print(f"  inverter {i+1}/4 staged.")
        await s.commit()
        print(f"  {len(modules)} modules committed (with geometry).")

        print("Creating inspection...")
        inspection = Inspection(
            site_id=site.id,
            inspection_date=datetime.now(timezone.utc) - timedelta(days=2),
            status=InspectionStatus.PROCESSED,
            pilot_name="Demo Pilot",
            drone_model="DJI Matrice 30T",
            thermal_sensor="DJI Zenmuse M30T (radiometric)",
            rgb_sensor="DJI Zenmuse M30T (48MP)",
            flight_altitude_m=50.0,
            gsd_cm=2.0,
            ambient_temp_c=25.0,
            irradiance_w_m2=850.0,
            wind_speed_ms=3.5,
            sky_conditions="Clear",
            capture_start=datetime.now(timezone.utc) - timedelta(days=2, hours=4),
            capture_end=datetime.now(timezone.utc) - timedelta(days=2, hours=2),
        )
        s.add(inspection)
        await s.flush()

        dt_result = await s.execute(
            select(DefectTypeModel).where(DefectTypeModel.vertical == VerticalType.SOLAR)
        )
        defect_types = {dt.code: dt for dt in dt_result.scalars().all()}
        if not defect_types:
            print("\nWARNING: defect_types not seeded. Run `alembic upgrade head` first.")
            return

        print("Generating ~80 synthetic defects...")
        random.seed(420)
        code_weights = [
            ("hotspot_single", 30),
            ("hotspot_multi", 15),
            ("soiling", 10),
            ("vegetation", 8),
            ("string_outage", 5),
            ("pid", 5),
            ("cell_crack", 3),
            ("junction_box", 2),
            ("bypass_diode", 2),
        ]
        codes_pool: list[str] = []
        for code, w in code_weights:
            codes_pool.extend([code] * w)

        defects: list[Defect] = []
        for _ in range(80):
            module = random.choice(modules)
            code = random.choice(codes_pool)
            dt = defect_types[code]
            affected = (
                random.randint(2, 8)
                if code in ("hotspot_multi", "pid", "string_outage")
                else 1
            )
            d_temp = (
                round(random.uniform(8, 20), 1)
                if code in ("hotspot_single", "hotspot_multi", "bypass_diode", "junction_box")
                else None
            )
            recovery_kw = (affected * 400 * 0.7) / 1000
            annual_loss = (
                round(random.uniform(50, 300), 2)
                if code in ("soiling", "vegetation")
                else round(recovery_kw * 5.0 * 365 * 0.05, 2)
            )
            lng = -115.5 + random.uniform(-0.01, 0.01)
            lat = 36.0 + random.uniform(-0.005, 0.005)
            defects.append(
                Defect(
                    inspection_id=inspection.id,
                    asset_id=module.id,
                    defect_type_id=dt.id,
                    severity=dt.default_severity,
                    status=DefectStatus.NEW,
                    location=f"SRID=4326;POINT({lng} {lat})",
                    delta_temp_c=d_temp,
                    affected_module_count=affected,
                    estimated_power_loss_kw=recovery_kw,
                    estimated_annual_loss_usd=annual_loss,
                    confidence=round(random.uniform(0.7, 0.98), 2),
                )
            )
        s.add_all(defects)
        await s.commit()
        print(f"  {len(defects)} defects committed.")

    print("\n--- Done ---")
    print("Org:    Terranova Demo (slug: terranova-demo)")
    print("Users:  admin@terranova.dev (admin), analyst@terranova.dev (analyst)")
    print("Site:   420MW Demo Site")
    print()
    print('In dev with AUTH_DEV_BYPASS=true, authenticate with:')
    print('  Authorization: Bearer dev-admin@terranova.dev')


if __name__ == "__main__":
    asyncio.run(seed())
