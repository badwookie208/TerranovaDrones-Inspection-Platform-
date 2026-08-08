"""The NERC CIP gate applies on EVERY surface that reads defects, not just two.

🔴 THE DEFECT. `_user_can_see_classified` was implemented inside
`defect_service.list` and `.get` and referenced nowhere else. Three other
surfaces read the same `Defect` rows and applied no classification filter at all:

    GET /api/v1/field/sites/{id}/sync          field_sync_service
    GET /api/v1/inspections/{id}/punch-list.*  punch_list_service   (CSV + PDF)
    GET /api/v1/sites/{id}/correlation         correlation_service

Each carries a "Customer-visibility gate (PR 5)" comment in exactly the place the
CIP predicate belongs — the two gates were added together and only one was
applied everywhere. A viewer refused a BCSI defect on `/defects` could download
that same defect, with GPS coordinates, from `punch-list.csv`; the punch list is
a deliverable that then LEAVES the platform to an EPC or contractor.

🔴 AND THE DEFAULT WAS OPEN. `nerc_cip_classification` is nullable and NULL meant
"visible to everyone". It is optional on the ingest path
(`inspection_findings.py`: `str | None = None`), so a substation batch that
omitted it landed outside the gate entirely — even on the two surfaces that did
filter. Patching the three surfaces without fixing this would have left the hole
open for any batch that omits the field.

⚠️ THE COUNTER-RISK, which most of this file exists to pin: `NULL` must NOT mean
"classified" everywhere. `site_service._validate_nerc_cip_field` rejects the
field with a 422 on any non-substation site, so EVERY solar defect has NULL. A
blanket fail-closed would have hidden every solar defect from every viewer and
field tech on the platform — trading a regulatory hole for a total outage of the
customer-facing product.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
import pytest_asyncio

from app.db.models import (
    Defect,
    DefectType,
    Inspection,
    InspectionStatus,
    NercCipClassification,
    Site,
    VerticalType,
)


async def _seed_site(db, org_id, *, vertical: VerticalType, name: str):
    site = Site(id=uuid4(), organization_id=org_id, name=name, vertical=vertical)
    db.add(site)
    await db.flush()
    insp = Inspection(id=uuid4(), site_id=site.id,
                      inspection_date=datetime.now(timezone.utc),
                      status=InspectionStatus.PROCESSED)
    db.add(insp)
    await db.flush()
    return site, insp


async def _seed_defect(db, insp_id, type_id, cip):
    d = Defect(id=uuid4(), inspection_id=insp_id, defect_type_id=type_id,
               severity=4, nerc_cip_classification=cip,
               visible_to_customer=True)
    db.add(d)
    await db.flush()
    return d


@pytest_asyncio.fixture
async def cip_fixture(db, seeded_org):
    """A substation site with one BCSI and one uncleared (NULL) defect, and a
    solar site with one NULL defect — the case that must stay visible.

    Defect types are seeded here because `clean_tables` truncates them per test.
    """
    org, _admin, _viewer = seeded_org

    sub_type = DefectType(id=uuid4(), vertical=VerticalType.SUBSTATION,
                          code="hot_bushing", display_name="Hot bushing",
                          default_severity=4)
    solar_type = DefectType(id=uuid4(), vertical=VerticalType.SOLAR,
                            code="hotspot", display_name="Hotspot",
                            default_severity=4)
    db.add_all([sub_type, solar_type])
    await db.flush()

    sub_site, sub_insp = await _seed_site(
        db, org.id, vertical=VerticalType.SUBSTATION, name="Sub A")
    bcsi = await _seed_defect(db, sub_insp.id, sub_type.id,
                              NercCipClassification.BCSI)
    uncleared = await _seed_defect(db, sub_insp.id, sub_type.id, None)

    solar_site, solar_insp = await _seed_site(
        db, org.id, vertical=VerticalType.SOLAR, name="Solar A")
    solar_defect = await _seed_defect(db, solar_insp.id, solar_type.id, None)

    await db.commit()
    return {
        "sub_site": sub_site, "sub_inspection": sub_insp,
        "bcsi_id": bcsi.id, "uncleared_id": uncleared.id,
        "solar_site": solar_site, "solar_inspection": solar_insp,
        "solar_defect_id": solar_defect.id,
    }


# --------------------------------------------------------------------------- #
# The three surfaces that had no gate                                          #
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_field_sync_does_not_leak_classified_defects(
    client, cip_fixture, viewer_headers,
):
    """🔴 The worst of the three in practice: this syncs to a device for OFFLINE
    storage, and the payload carries `nerc_cip_classification`, `location`
    (GPS) and `delta_temp_c`."""
    site_id = cip_fixture["sub_site"].id
    r = await client.get(f"/api/v1/field/sites/{site_id}/sync",
                         headers=viewer_headers)

    assert r.status_code == 200, r.text
    returned = {d["id"] for d in r.json()["defects"]}
    assert str(cip_fixture["bcsi_id"]) not in returned
    assert str(cip_fixture["uncleared_id"]) not in returned


@pytest.mark.asyncio
async def test_punch_list_csv_does_not_leak_classified_defects(
    client, cip_fixture, viewer_headers,
):
    """This deliverable LEAVES the platform — it is handed to an EPC — and
    carries latitude/longitude per row."""
    insp_id = cip_fixture["sub_inspection"].id
    r = await client.get(f"/api/v1/inspections/{insp_id}/punch-list.csv",
                         headers=viewer_headers)

    assert r.status_code == 200, r.text
    body = r.text
    assert str(cip_fixture["bcsi_id"])[:8] not in body
    assert str(cip_fixture["uncleared_id"])[:8] not in body


@pytest.mark.asyncio
async def test_admin_still_gets_the_classified_rows(
    client, cip_fixture, admin_headers,
):
    """Guards the guard. A gate that denies everyone is not a gate — admins and
    analysts have the compliance-review workflow need the design grants them."""
    insp_id = cip_fixture["sub_inspection"].id
    r = await client.get(f"/api/v1/defects?inspection_id={insp_id}",
                         headers=admin_headers)

    assert r.status_code == 200, r.text
    returned = {d["id"] for d in r.json()["items"]}
    assert str(cip_fixture["bcsi_id"]) in returned
    assert str(cip_fixture["uncleared_id"]) in returned


# --------------------------------------------------------------------------- #
# The counter-risk: solar must be untouched                                    #
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_viewer_sees_null_defect_on_a_SOLAR_site(
    client, cip_fixture, viewer_headers,
):
    """⚠️ THE TEST THAT STOPS THIS FIX BEING A CATASTROPHE.

    Every solar defect has `nerc_cip_classification = NULL`, because
    `site_service._validate_nerc_cip_field` 422s the field on any non-substation
    site. If NULL were treated as classified everywhere, this returns nothing
    and every solar customer's viewers lose their entire defect list.
    """
    insp_id = cip_fixture["solar_inspection"].id
    r = await client.get(f"/api/v1/defects?inspection_id={insp_id}",
                         headers=viewer_headers)

    assert r.status_code == 200, r.text
    returned = {d["id"] for d in r.json()["items"]}
    assert str(cip_fixture["solar_defect_id"]) in returned


@pytest.mark.asyncio
async def test_solar_field_sync_still_returns_its_defects(
    client, cip_fixture, viewer_headers,
):
    """Same counter-risk on the surface being newly gated — a field tech on a
    solar site must still get their work."""
    site_id = cip_fixture["solar_site"].id
    r = await client.get(f"/api/v1/field/sites/{site_id}/sync",
                         headers=viewer_headers)

    assert r.status_code == 200, r.text
    returned = {d["id"] for d in r.json()["defects"]}
    assert str(cip_fixture["solar_defect_id"]) in returned


# --------------------------------------------------------------------------- #
# The predicate itself                                                         #
# --------------------------------------------------------------------------- #


def test_the_predicate_is_shared_not_reimplemented():
    """🔑 The bug was one gate implemented in one module and forgotten in three
    others. Pinning that every surface imports the SAME predicate is what stops
    the next surface re-deriving its own."""
    import inspect

    from app.services import (
        correlation_service,
        field_sync_service,
        punch_list_service,
    )
    from app.services.defect_service import classified_visibility_clause

    for mod in (field_sync_service, punch_list_service, correlation_service):
        src = inspect.getsource(mod)
        assert "classified_visibility_clause" in src, (
            f"{mod.__name__} does not use the shared CIP predicate")
    assert classified_visibility_clause("admin", VerticalType.SUBSTATION) is None


def test_unknown_roles_fail_closed():
    """An unrecognised or absent role must not bypass the gate."""
    from app.services.defect_service import classified_visibility_clause

    for role in (None, "", "unknown_role", "field_tech", "viewer"):
        assert classified_visibility_clause(role, VerticalType.SUBSTATION) is not None
