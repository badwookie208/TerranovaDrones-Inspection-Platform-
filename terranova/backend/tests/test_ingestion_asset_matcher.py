"""Asset matcher integration tests — hits PostGIS."""
from __future__ import annotations

from uuid import uuid4

import pytest_asyncio
from sqlalchemy import text

from app.db.models import Asset, AssetType, Site, VerticalType
from app.ingestion.asset_matcher import (
    match_defect_to_asset,
    match_defects_to_assets_batch,
)


@pytest_asyncio.fixture
async def site_with_modules(db, seeded_org):
    org, _, _ = seeded_org
    site = Site(
        organization_id=org.id,
        name="Matcher Site",
        vertical=VerticalType.SOLAR,
    )
    db.add(site)
    await db.flush()

    # Module A: tiny polygon footprint around (-115.50, 36.00)
    # Module B: point at (-115.51, 36.01)
    # Module C: point at (-115.60, 36.10) — far away
    module_a = Asset(
        id=uuid4(),
        site_id=site.id,
        asset_type=AssetType.MODULE,
        name="MOD-A",
        external_id="MOD-A",
        geometry=(
            "SRID=4326;POLYGON(("
            "-115.5005 35.9995, -115.4995 35.9995, "
            "-115.4995 36.0005, -115.5005 36.0005, "
            "-115.5005 35.9995"
            "))"
        ),
    )
    module_b = Asset(
        id=uuid4(),
        site_id=site.id,
        asset_type=AssetType.MODULE,
        name="MOD-B",
        external_id="MOD-B",
        geometry="SRID=4326;POINT(-115.51 36.01)",
    )
    module_c = Asset(
        id=uuid4(),
        site_id=site.id,
        asset_type=AssetType.MODULE,
        name="MOD-C",
        external_id="MOD-C",
        geometry="SRID=4326;POINT(-115.60 36.10)",
    )
    db.add_all([module_a, module_b, module_c])
    await db.commit()
    return site, {"A": module_a, "B": module_b, "C": module_c}


async def test_contains_match_picks_polygon(db, site_with_modules):
    site, mods = site_with_modules
    # Point inside MOD-A's footprint
    asset_id = await match_defect_to_asset(db, site.id, lat=36.0, lng=-115.5)
    assert asset_id == mods["A"].id


async def test_nearest_within_radius_picks_closest(db, site_with_modules):
    site, mods = site_with_modules
    # Point ~50cm from MOD-B (point geometry). Outside any polygon.
    asset_id = await match_defect_to_asset(
        db, site.id, lat=36.0100045, lng=-115.5100, radius_meters=5.0
    )
    assert asset_id == mods["B"].id


async def test_outside_radius_returns_none(db, site_with_modules):
    site, _ = site_with_modules
    # Far from anything — well over 1m radius from any module
    asset_id = await match_defect_to_asset(
        db, site.id, lat=37.0, lng=-114.0, radius_meters=1.0
    )
    assert asset_id is None


async def test_match_filters_by_site(db, site_with_modules, seeded_other_org):
    site, mods = site_with_modules
    other_org, _ = seeded_other_org
    # Another site (different org) with a module at exactly the same coords as MOD-A
    other_site = Site(
        organization_id=other_org.id,
        name="Other Site",
        vertical=VerticalType.SOLAR,
    )
    db.add(other_site)
    await db.flush()
    db.add(
        Asset(
            id=uuid4(),
            site_id=other_site.id,
            asset_type=AssetType.MODULE,
            name="OTHER-MOD",
            external_id="OTHER-MOD",
            geometry=(
                "SRID=4326;POLYGON(("
                "-115.5005 35.9995, -115.4995 35.9995, "
                "-115.4995 36.0005, -115.5005 36.0005, "
                "-115.5005 35.9995"
                "))"
            ),
        )
    )
    await db.commit()

    # Match against original site — should still return MOD-A, NOT the cross-site module
    asset_id = await match_defect_to_asset(db, site.id, lat=36.0, lng=-115.5)
    assert asset_id == mods["A"].id


async def test_match_ignores_non_module_assets(db, seeded_org):
    org, _, _ = seeded_org
    site = Site(organization_id=org.id, name="S", vertical=VerticalType.SOLAR)
    db.add(site)
    await db.flush()
    # Only inverters exist — match for MODULE should return None
    db.add(
        Asset(
            id=uuid4(),
            site_id=site.id,
            asset_type=AssetType.INVERTER,
            name="INV",
            geometry="SRID=4326;POINT(-115.5 36.0)",
        )
    )
    await db.commit()
    asset_id = await match_defect_to_asset(
        db, site.id, lat=36.0, lng=-115.5, radius_meters=10.0
    )
    assert asset_id is None


# --- batch matcher (readiness #3: removes the per-defect N+1) -----------------

async def test_batch_match_semantics_and_order(db, site_with_modules):
    site, mods = site_with_modules
    points = [
        (36.0, -115.5),           # inside MOD-A polygon → contains
        (36.0100045, -115.5100),  # ~0.5 m from MOD-B → nearest within radius
        (37.0, -114.0),           # far → None
    ]
    result = await match_defects_to_assets_batch(
        db, site.id, points, radius_meters=5.0
    )
    assert result == [mods["A"].id, mods["B"].id, None]


async def test_batch_match_agrees_with_single_matcher(db, site_with_modules):
    site, _mods = site_with_modules
    points = [
        (36.0, -115.5),
        (36.0100045, -115.5100),
        (37.0, -114.0),
        (36.01, -115.51),  # exactly on MOD-B → nearest at distance 0
    ]
    batch = await match_defects_to_assets_batch(
        db, site.id, points, radius_meters=5.0
    )
    single = [
        await match_defect_to_asset(
            db, site.id, lat=lat, lng=lng, radius_meters=5.0
        )
        for (lat, lng) in points
    ]
    assert batch == single


async def test_batch_match_chunking_preserves_order(db, site_with_modules):
    # chunk_size=1 forces one query per point; order must survive across chunks.
    site, mods = site_with_modules
    points = [(36.0, -115.5), (37.0, -114.0), (36.01, -115.51)]
    result = await match_defects_to_assets_batch(
        db, site.id, points, radius_meters=5.0, chunk_size=1
    )
    assert result == [mods["A"].id, None, mods["B"].id]


async def test_batch_match_empty_returns_empty(db, site_with_modules):
    site, _ = site_with_modules
    assert await match_defects_to_assets_batch(db, site.id, []) == []
