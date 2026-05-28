import pytest_asyncio


@pytest_asyncio.fixture
async def inspection_id(client, seeded_org, admin_headers):
    site = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Defect Site", "vertical": "solar"},
    )
    insp = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={"site_id": site.json()["id"], "inspection_date": "2026-05-25T10:00:00Z"},
    )
    return insp.json()["id"]


async def test_create_defect(
    client, admin_headers, inspection_id, seeded_defect_types
):
    dt = seeded_defect_types["hotspot_multi"]
    r = await client.post(
        "/api/v1/defects",
        headers=admin_headers,
        json={
            "inspection_id": inspection_id,
            "defect_type_id": str(dt.id),
            "severity": 4,
            "affected_module_count": 3,
            "delta_temp_c": 12.5,
            "estimated_annual_loss_usd": 240.0,
            "location": {"lat": 36.0, "lng": -115.5},
        },
    )
    assert r.status_code == 201
    body = r.json()
    assert body["severity"] == 4
    assert body["status"] == "new"
    assert body["location"] == {"lat": 36.0, "lng": -115.5}


async def test_list_defects_filtered_by_severity(
    client, admin_headers, inspection_id, seeded_defect_types
):
    dt_high = seeded_defect_types["string_outage"]
    dt_low = seeded_defect_types["soiling"]
    await client.post(
        "/api/v1/defects",
        headers=admin_headers,
        json={
            "inspection_id": inspection_id,
            "defect_type_id": str(dt_high.id),
            "severity": 5,
        },
    )
    await client.post(
        "/api/v1/defects",
        headers=admin_headers,
        json={
            "inspection_id": inspection_id,
            "defect_type_id": str(dt_low.id),
            "severity": 2,
        },
    )
    r = await client.get(
        "/api/v1/defects", headers=admin_headers, params={"severity_min": 4}
    )
    assert r.status_code == 200
    assert r.json()["total"] == 1
    assert r.json()["items"][0]["severity"] == 5


async def test_patch_defect_acknowledge_sets_audit_fields(
    client, admin_headers, inspection_id, seeded_defect_types, seeded_org, db
):
    dt = seeded_defect_types["hotspot_multi"]
    create = await client.post(
        "/api/v1/defects",
        headers=admin_headers,
        json={
            "inspection_id": inspection_id,
            "defect_type_id": str(dt.id),
            "severity": 4,
        },
    )
    defect_id = create.json()["id"]

    _, admin, _ = seeded_org
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=admin_headers,
        json={"status": "acknowledged"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "acknowledged"
    assert body["acknowledged_at"] is not None
    assert body["acknowledged_by"] == str(admin.id)


async def test_patch_defect_resolve_sets_resolved_at(
    client, admin_headers, inspection_id, seeded_defect_types
):
    dt = seeded_defect_types["hotspot_multi"]
    create = await client.post(
        "/api/v1/defects",
        headers=admin_headers,
        json={
            "inspection_id": inspection_id,
            "defect_type_id": str(dt.id),
            "severity": 4,
        },
    )
    defect_id = create.json()["id"]
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=admin_headers,
        json={"status": "resolved"},
    )
    assert r.status_code == 200
    assert r.json()["resolved_at"] is not None


async def test_asset_path_walks_parent_chain(
    client, admin_headers, inspection_id, seeded_defect_types, seeded_org, db
):
    """Create inverter → combiner → string → module, mount a defect on the
    module, and assert the asset_path endpoint walks the chain root-first."""
    from uuid import uuid4

    from app.db.models import Asset, AssetType, Defect, Site

    # Find the site for this inspection via the existing fixture chain
    from sqlalchemy import select

    from app.db.models import Inspection

    insp = (
        await db.execute(select(Inspection).where(Inspection.id == inspection_id))
    ).scalar_one()
    site_id = insp.site_id

    inv_id = uuid4()
    cb_id = uuid4()
    st_id = uuid4()
    mod_id = uuid4()

    db.add_all([
        Asset(id=inv_id, site_id=site_id, asset_type=AssetType.INVERTER, name="INV1", external_id="INV1"),
        Asset(id=cb_id, site_id=site_id, parent_id=inv_id, asset_type=AssetType.COMBINER, name="CB1", external_id="INV1-CB1"),
        Asset(id=st_id, site_id=site_id, parent_id=cb_id, asset_type=AssetType.STRING, name="S1", external_id="INV1-CB1-S1"),
        Asset(id=mod_id, site_id=site_id, parent_id=st_id, asset_type=AssetType.MODULE, name="M1", external_id="INV1-CB1-S1-M1"),
    ])
    await db.commit()

    dt = seeded_defect_types["hotspot_multi"]
    create = await client.post(
        "/api/v1/defects",
        headers=admin_headers,
        json={
            "inspection_id": inspection_id,
            "asset_id": str(mod_id),
            "defect_type_id": str(dt.id),
            "severity": 4,
        },
    )
    defect_id = create.json()["id"]

    r = await client.get(
        f"/api/v1/defects/{defect_id}/asset-path", headers=admin_headers
    )
    assert r.status_code == 200
    body = r.json()
    assert body["defect_id"] == defect_id
    # Root-first ordering: inverter → combiner → string → module
    crumbs = body["crumbs"]
    assert len(crumbs) == 4
    assert [c["asset_type"] for c in crumbs] == [
        "inverter",
        "combiner",
        "string",
        "module",
    ]
    assert [c["external_id"] for c in crumbs] == [
        "INV1",
        "INV1-CB1",
        "INV1-CB1-S1",
        "INV1-CB1-S1-M1",
    ]


async def test_asset_path_empty_for_unmapped_defect(
    client, admin_headers, inspection_id, seeded_defect_types
):
    """Defects with no asset_id return crumbs=[]."""
    dt = seeded_defect_types["hotspot_multi"]
    create = await client.post(
        "/api/v1/defects",
        headers=admin_headers,
        json={
            "inspection_id": inspection_id,
            "defect_type_id": str(dt.id),
            "severity": 3,
        },
    )
    defect_id = create.json()["id"]

    r = await client.get(
        f"/api/v1/defects/{defect_id}/asset-path", headers=admin_headers
    )
    assert r.status_code == 200
    body = r.json()
    assert body["crumbs"] == []


async def test_delete_defect(
    client, admin_headers, inspection_id, seeded_defect_types
):
    dt = seeded_defect_types["soiling"]
    create = await client.post(
        "/api/v1/defects",
        headers=admin_headers,
        json={
            "inspection_id": inspection_id,
            "defect_type_id": str(dt.id),
            "severity": 2,
        },
    )
    defect_id = create.json()["id"]
    r = await client.delete(f"/api/v1/defects/{defect_id}", headers=admin_headers)
    assert r.status_code == 204
