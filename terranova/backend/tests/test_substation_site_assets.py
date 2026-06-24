"""G1.β endpoint tests for substation Site + Asset.

Two surfaces:
1. **Site.nerc_cip_classification** — new field exposed via the
   Site CRUD endpoints. Required on substation sites; rejected on
   non-substation sites.
2. **Asset hierarchy enforcement** — substation equipment types
   (bushing, ct_pt, breaker, etc.) must be parented by a BAY.
   BAY assets must have parent_id=None.

The bay_id round-trip contract (operator-side bay_id string →
SaaS Asset.external_id) is covered by the test that creates a BAY
with external_id set to a multi-word string.
"""
from __future__ import annotations

from uuid import uuid4

import pytest


# ---------------------------------------------------------------------------
# Site.nerc_cip_classification
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_substation_site_with_nerc_cip(
    client, seeded_org, admin_headers,
):
    """Substation Site with `nerc_cip_classification` round-trips."""
    r = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={
            "name": "Acme Substation Bay 4",
            "vertical": "substation",
            "nerc_cip_classification": "BCSI",
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["nerc_cip_classification"] == "BCSI"
    assert body["vertical"] == "substation"


@pytest.mark.asyncio
async def test_create_substation_site_without_nerc_cip_is_null(
    client, seeded_org, admin_headers,
):
    """`nerc_cip_classification` is nullable; operator may leave unset
    (publishability gate handles 'unknown' on the operator side)."""
    r = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Substation B", "vertical": "substation"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["nerc_cip_classification"] is None


@pytest.mark.asyncio
async def test_create_solar_site_rejects_nerc_cip(
    client, seeded_org, admin_headers,
):
    """`nerc_cip_classification` is substation-only. Solar sites with
    the field set get 422 — surface the misuse rather than silently
    dropping the value."""
    r = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={
            "name": "Permian Solar Block 1",
            "vertical": "solar",
            "nerc_cip_classification": "public",
        },
    )
    assert r.status_code == 422, r.text
    assert "substation" in r.json()["error"]["message"].lower()


@pytest.mark.asyncio
async def test_create_substation_site_rejects_invalid_nerc_cip(
    client, seeded_org, admin_headers,
):
    """The 4 valid values are BCSI/CEII/public/unknown; anything else
    gets 422 with the allowed list in the error."""
    r = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={
            "name": "Substation C",
            "vertical": "substation",
            "nerc_cip_classification": "TOP_SECRET",
        },
    )
    assert r.status_code == 422, r.text
    detail = r.json()["error"]["message"]
    assert "TOP_SECRET" in detail
    assert "BCSI" in detail and "CEII" in detail


@pytest.mark.asyncio
async def test_patch_substation_nerc_cip(
    client, seeded_org, admin_headers,
):
    """Patching an existing substation site's NERC CIP from one valid
    value to another works."""
    create = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={
            "name": "Substation D",
            "vertical": "substation",
            "nerc_cip_classification": "unknown",
        },
    )
    site_id = create.json()["id"]
    r = await client.patch(
        f"/api/v1/sites/{site_id}",
        headers=admin_headers,
        json={"nerc_cip_classification": "public"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["nerc_cip_classification"] == "public"


@pytest.mark.asyncio
async def test_solar_site_nerc_cip_read_is_null(
    client, seeded_org, admin_headers,
):
    """Solar sites in the wild have `nerc_cip_classification = None`
    on read (not omitted from the response shape)."""
    create = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Solar Block", "vertical": "solar"},
    )
    site_id = create.json()["id"]
    r = await client.get(f"/api/v1/sites/{site_id}", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert "nerc_cip_classification" in body
    assert body["nerc_cip_classification"] is None


# ---------------------------------------------------------------------------
# Asset hierarchy enforcement
# ---------------------------------------------------------------------------


async def _create_substation_site(client, admin_headers) -> str:
    r = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={
            "name": "Acme Substation",
            "vertical": "substation",
            "nerc_cip_classification": "public",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.mark.asyncio
async def test_create_bay_succeeds_with_null_parent(
    client, seeded_org, admin_headers,
):
    """BAY is top-level; parent_id MUST be None."""
    site_id = await _create_substation_site(client, admin_headers)
    r = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "asset_type": "bay",
            "external_id": "Bay 4 / 138kV / Breaker 4-3",
            "name": "Bay 4",
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["asset_type"] == "bay"
    # bay_id round-trip via external_id (the contract from G1.β decision)
    assert body["external_id"] == "Bay 4 / 138kV / Breaker 4-3"


@pytest.mark.asyncio
async def test_create_bay_with_parent_rejected(
    client, seeded_org, admin_headers,
):
    """BAY with non-null parent_id is 422 — BAYs are top-level."""
    site_id = await _create_substation_site(client, admin_headers)
    parent_bay = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={"site_id": site_id, "asset_type": "bay", "external_id": "Bay 1"},
    )
    parent_id = parent_bay.json()["id"]

    r = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "asset_type": "bay",
            "parent_id": parent_id,
            "external_id": "Bay 2",
        },
    )
    assert r.status_code == 422
    assert "top-level" in r.json()["error"]["message"].lower()


@pytest.mark.asyncio
async def test_create_equipment_under_bay_succeeds(
    client, seeded_org, admin_headers,
):
    """Substation equipment (bushing, breaker, etc.) parented by a BAY
    in the same site is accepted."""
    site_id = await _create_substation_site(client, admin_headers)
    bay = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={"site_id": site_id, "asset_type": "bay", "external_id": "Bay 1"},
    )
    bay_id = bay.json()["id"]

    for eq_type in ("bushing", "breaker", "disconnect_switch",
                    "transformer_radiator", "transformer_tank",
                    "ct_pt", "insulator", "conductor", "arrester"):
        r = await client.post(
            "/api/v1/assets",
            headers=admin_headers,
            json={
                "site_id": site_id,
                "asset_type": eq_type,
                "parent_id": bay_id,
                "external_id": f"{eq_type}-1",
            },
        )
        assert r.status_code == 201, f"{eq_type} create failed: {r.text}"


@pytest.mark.asyncio
async def test_create_equipment_without_parent_rejected(
    client, seeded_org, admin_headers,
):
    """Substation equipment without a parent_id is 422 — the hierarchy
    requires a BAY parent."""
    site_id = await _create_substation_site(client, admin_headers)
    r = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "asset_type": "bushing",
            "external_id": "orphan-bushing",
        },
    )
    assert r.status_code == 422
    assert "BAY" in r.json()["error"]["message"]


@pytest.mark.asyncio
async def test_create_equipment_under_non_bay_rejected(
    client, seeded_org, admin_headers,
):
    """Substation equipment whose parent is the wrong asset_type
    (e.g. another piece of equipment) is 422."""
    site_id = await _create_substation_site(client, admin_headers)
    bay = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={"site_id": site_id, "asset_type": "bay", "external_id": "Bay 1"},
    )
    bushing = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "asset_type": "bushing",
            "parent_id": bay.json()["id"],
            "external_id": "bushing-1",
        },
    )
    bushing_id = bushing.json()["id"]

    # Try to create a breaker parented by the bushing (should fail).
    r = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "asset_type": "breaker",
            "parent_id": bushing_id,
            "external_id": "wrong-parent-breaker",
        },
    )
    assert r.status_code == 422
    detail = r.json()["error"]["message"]
    assert "BAY" in detail
    assert "bushing" in detail.lower()


@pytest.mark.asyncio
async def test_solar_asset_hierarchy_unaffected(
    client, seeded_org, admin_headers,
):
    """Solar asset types (inverter, combiner, string, module, tracker_row)
    have no hierarchy constraints from G1.β. The existing
    same-site parent check still applies."""
    create = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Solar A", "vertical": "solar"},
    )
    site_id = create.json()["id"]
    # An inverter with no parent — fine.
    r1 = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "asset_type": "inverter",
            "external_id": "INV-1",
        },
    )
    assert r1.status_code == 201, r1.text
    inv_id = r1.json()["id"]
    # A combiner under the inverter — also fine.
    r2 = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "asset_type": "combiner",
            "parent_id": inv_id,
            "external_id": "CB-1",
        },
    )
    assert r2.status_code == 201


@pytest.mark.asyncio
async def test_legacy_substation_asset_types_permissive(
    client, seeded_org, admin_headers,
):
    """Legacy TRANSFORMER + SWITCHGEAR don't trigger BAY-parent
    enforcement (they pre-date the BAY hierarchy)."""
    site_id = await _create_substation_site(client, admin_headers)
    for legacy in ("transformer", "switchgear"):
        r = await client.post(
            "/api/v1/assets",
            headers=admin_headers,
            json={
                "site_id": site_id,
                "asset_type": legacy,
                "external_id": f"legacy-{legacy}",
            },
        )
        assert r.status_code == 201, f"legacy {legacy} should be permissive: {r.text}"


@pytest.mark.asyncio
async def test_patch_equipment_parent_revalidates_hierarchy(
    client, seeded_org, admin_headers,
):
    """Updating an equipment asset's parent_id re-runs hierarchy
    validation — can't move a bushing from under a BAY to under another
    bushing."""
    site_id = await _create_substation_site(client, admin_headers)
    bay = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={"site_id": site_id, "asset_type": "bay", "external_id": "Bay 1"},
    )
    bushing_a = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "asset_type": "bushing",
            "parent_id": bay.json()["id"],
            "external_id": "bushing-A",
        },
    )
    bushing_b = await client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "site_id": site_id,
            "asset_type": "bushing",
            "parent_id": bay.json()["id"],
            "external_id": "bushing-B",
        },
    )
    # Try to re-parent bushing_b under bushing_a (should fail).
    r = await client.patch(
        f"/api/v1/assets/{bushing_b.json()['id']}",
        headers=admin_headers,
        json={"parent_id": bushing_a.json()["id"]},
    )
    assert r.status_code == 422
    assert "BAY" in r.json()["error"]["message"]
