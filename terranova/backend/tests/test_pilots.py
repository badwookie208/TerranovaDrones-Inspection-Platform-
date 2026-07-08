"""Tests for the managed-flight pilot directory (Move #4 PR α.1).

Pilots are platform-scoped, so there's no per-org isolation to enforce — the
interesting surface is the PostGIS ``available`` geo-match: in-range vs
out-of-range, nearest-first ordering, active-only, and the substation track.
"""
from __future__ import annotations

from app.db.models import Pilot


def _pilot(
    name: str,
    email: str,
    lat: float | None,
    lng: float | None,
    *,
    radius_km: float = 200.0,
    status: str = "active",
    substation: bool = False,
) -> Pilot:
    return Pilot(
        name=name,
        email=email,
        home_location=(f"SRID=4326;POINT({lng} {lat})" if lat is not None else None),
        service_radius_km=radius_km,
        status=status,
        accepts_substation=substation,
    )


async def _add(db, *pilots: Pilot) -> None:
    for p in pilots:
        db.add(p)
    await db.commit()


async def test_list_pilots_empty(client, admin_headers, seeded_org):
    r = await client.get("/api/v1/pilots", headers=admin_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["items"] == []
    assert body["total"] == 0


async def test_list_pilots_active_only_sorted_by_name(client, admin_headers, seeded_org, db):
    await _add(
        db,
        _pilot("Zoe Active", "zoe@p.dev", 31.9, -102.1),
        _pilot("Alice Active", "alice@p.dev", 31.9, -102.1),
        _pilot("Bob Inactive", "bob@p.dev", 31.9, -102.1, status="inactive"),
    )
    r = await client.get("/api/v1/pilots", headers=admin_headers)
    assert r.status_code == 200, r.text
    names = [i["name"] for i in r.json()["items"]]
    assert names == ["Alice Active", "Zoe Active"]  # inactive excluded, name-sorted


async def test_pilots_are_platform_shared_across_orgs(
    client, admin_headers, other_headers, seeded_org, seeded_other_org, db
):
    # Not org-scoped: org A and org B browse the identical directory.
    await _add(db, _pilot("Shared Pilot", "shared@p.dev", 31.9, -102.1))
    ra = await client.get("/api/v1/pilots", headers=admin_headers)
    rb = await client.get("/api/v1/pilots", headers=other_headers)
    assert ra.status_code == 200 and rb.status_code == 200
    assert [i["id"] for i in ra.json()["items"]] == [i["id"] for i in rb.json()["items"]]
    assert len(ra.json()["items"]) == 1


async def test_available_near_in_range_nearest_first(client, admin_headers, seeded_org, db):
    # Site at West Texas 31.9, -102.1.
    await _add(
        db,
        _pilot("Near", "near@p.dev", 31.9, -102.1, radius_km=100),        # ~0 km
        _pilot("Mid", "mid@p.dev", 32.0, -102.2, radius_km=100),          # ~15 km
        _pilot("FarInRange", "far@p.dev", 33.0, -102.1, radius_km=300),   # ~122 km, radius covers
        _pilot("OutOfRange", "out@p.dev", 40.0, -100.0, radius_km=50),    # far, radius too small
        _pilot("Inactive", "inact@p.dev", 31.9, -102.1, radius_km=100, status="inactive"),
    )
    r = await client.get(
        "/api/v1/pilots/available?site_lat=31.9&site_lng=-102.1", headers=admin_headers
    )
    assert r.status_code == 200, r.text
    rows = r.json()
    assert [p["name"] for p in rows] == ["Near", "Mid", "FarInRange"]
    dists = [p["distance_km"] for p in rows]
    assert dists == sorted(dists)  # nearest-first
    assert dists[0] < 1  # Near is essentially on the site


async def test_available_near_substation_filter(client, admin_headers, seeded_org, db):
    await _add(
        db,
        _pilot("SolarOnly", "solar@p.dev", 31.9, -102.1, substation=False),
        _pilot("SubCleared", "sub@p.dev", 31.9, -102.1, substation=True),
    )
    r = await client.get(
        "/api/v1/pilots/available?site_lat=31.9&site_lng=-102.1&accepts_substation=true",
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text
    assert [p["name"] for p in r.json()] == ["SubCleared"]


async def test_available_near_excludes_pilots_without_home(client, admin_headers, seeded_org, db):
    await _add(db, _pilot("No Home", "nohome@p.dev", None, None, radius_km=5000))
    r = await client.get(
        "/api/v1/pilots/available?site_lat=31.9&site_lng=-102.1", headers=admin_headers
    )
    assert r.status_code == 200, r.text
    assert r.json() == []


async def test_available_near_requires_valid_coords(client, admin_headers, seeded_org):
    r = await client.get(
        "/api/v1/pilots/available?site_lat=200&site_lng=-102.1", headers=admin_headers
    )
    assert r.status_code == 422, r.text  # lat out of [-90, 90]
