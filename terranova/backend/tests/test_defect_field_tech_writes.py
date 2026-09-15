"""A field_tech may close out work on a site they are assigned to — and only
that.

Before this, `PATCH /defects/{id}` was gated `require_staff_or_role("admin",
"analyst")`, so every Mark-resolved the mobile app sent returned 403. The app
swallowed the error and painted a green tick, so the technician's day was lost
silently. These tests pin both halves: the write now works, and it stays
narrow.
"""
from __future__ import annotations

import pytest_asyncio

from app.db.models import User, UserRole

FIELD_TECH_HEADERS = {"Authorization": "Bearer dev-fieldtech@test.dev"}


@pytest_asyncio.fixture
async def field_tech(db, seeded_org):
    org, _, _ = seeded_org
    u = User(
        organization_id=org.id,
        clerk_user_id="user_test_fieldtech",
        email="fieldtech@test.dev",
        full_name="Field Tech",
        role=UserRole.FIELD_TECH,
    )
    db.add(u)
    await db.commit()
    await db.refresh(u)
    return u


async def _site_with_defect(client, admin_headers, seeded_defect_types, name):
    """Create a site + inspection + one defect. Returns (site_id, defect_id)."""
    site = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": name, "vertical": "solar"},
    )
    assert site.status_code == 201, site.text
    site_id = site.json()["id"]

    insp = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={"site_id": site_id, "inspection_date": "2026-09-12T10:00:00Z"},
    )
    assert insp.status_code == 201, insp.text

    dt = seeded_defect_types["hotspot_multi"]
    d = await client.post(
        "/api/v1/defects",
        headers=admin_headers,
        json={
            "inspection_id": insp.json()["id"],
            "defect_type_id": str(dt.id),
            "severity": 4,
        },
    )
    assert d.status_code == 201, d.text
    return site_id, d.json()["id"]


async def _assign(client, admin_headers, site_id, tech_id):
    r = await client.post(
        f"/api/v1/sites/{site_id}/technicians",
        headers=admin_headers,
        json={"user_id": str(tech_id)},
    )
    assert r.status_code == 204, r.text


# --------------------------------------------------------------------------
# The write the mobile app depends on
# --------------------------------------------------------------------------

async def test_field_tech_can_resolve_defect_on_assigned_site(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech,
):
    site_id, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Assigned Site"
    )
    await _assign(client, admin_headers, site_id, field_tech.id)

    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"status": "resolved"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "resolved"
    assert body["resolved_at"] is not None


async def test_field_tech_cannot_dismiss_directly_anymore(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech,
):
    """SUPERSEDED POLICY. #847 let a technician set `dismissed` so a false
    positive would not be laundered into `resolved`. The owner's 2026-09-15
    decision ("field proposes, office confirms" — see
    docs/scoping/field-assessment-second-signature-2026-09-15.md) moved that
    to `field_assessment="not_a_defect"`, which the office confirms. A finding
    cannot acquire a "not real" label from one unsupervised tap; the hard
    negative is still recorded, as a proposal (tests/test_field_assessment.py).
    """
    site_id, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Assigned Site"
    )
    await _assign(client, admin_headers, site_id, field_tech.id)

    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"status": "dismissed", "notes": "ground glint, not a module"},
    )
    assert r.status_code == 403, r.text
    assert "dismissed" in r.json()["error"]["message"]

    # …and the status is untouched on the record.
    check = await client.get(f"/api/v1/defects/{defect_id}", headers=admin_headers)
    assert check.json()["status"] == "new"


async def test_undo_clears_resolved_at(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech,
):
    """The mobile Undo sends status=new. A stale `resolved_at` made the detail
    sheet render "Resolved <date>" over a defect whose status is `new`."""
    site_id, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Assigned Site"
    )
    await _assign(client, admin_headers, site_id, field_tech.id)

    await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"status": "resolved"},
    )
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"status": "new"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "new"
    assert r.json()["resolved_at"] is None


# --------------------------------------------------------------------------
# …and only that
# --------------------------------------------------------------------------

async def test_field_tech_cannot_resolve_on_unassigned_site(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech,
):
    """404, not 403 — same info-theoretic isolation the read paths use: an
    unassigned site must not be distinguishable from one that does not exist."""
    _, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Unassigned Site"
    )
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"status": "resolved"},
    )
    assert r.status_code == 404, r.text


async def test_field_tech_cannot_regrade_severity(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech,
):
    """A field verdict must never silently rewrite the finding the customer
    was sent."""
    site_id, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Assigned Site"
    )
    await _assign(client, admin_headers, site_id, field_tech.id)

    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"severity": 1},
    )
    assert r.status_code == 403, r.text
    # The envelope is {"error": {"code", "message", "details"}} — the message
    # names the offending field so the mobile client can show the technician
    # something better than "403".
    assert r.json()["error"]["code"] == "FORBIDDEN"
    assert "severity" in r.json()["error"]["message"]

    # The severity is unchanged on the record, not merely rejected in transit.
    check = await client.get(
        f"/api/v1/defects/{defect_id}", headers=admin_headers
    )
    assert check.json()["severity"] == 4


async def test_field_tech_cannot_set_an_office_dispatch_status(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech,
):
    site_id, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Assigned Site"
    )
    await _assign(client, admin_headers, site_id, field_tech.id)

    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"status": "work_ordered"},
    )
    assert r.status_code == 403, r.text


async def test_field_tech_cannot_photograph_an_unassigned_defect(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech,
):
    """The photo upload already allowed `field_tech` — and was the one defect
    write that never checked site assignment."""
    _, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Unassigned Site"
    )
    r = await client.post(
        f"/api/v1/defects/{defect_id}/photos",
        headers=FIELD_TECH_HEADERS,
        files={"file": ("photo.jpg", b"\xff\xd8\xff\xe0not-a-real-jpeg", "image/jpeg")},
    )
    assert r.status_code == 404, r.text


async def test_replayed_resolve_does_not_move_the_timestamp(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech,
):
    """The offline outbox replays on every sync, so the same
    {"status": "resolved"} arrives more than once. `resolved_at` must record
    when the work was done, not when the phone last found signal.

    Without the `d.status != RESOLVED` guard this test is the only thing that
    fails — every other test in this file stays green.
    """
    site_id, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Assigned Site"
    )
    await _assign(client, admin_headers, site_id, field_tech.id)

    first = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"status": "resolved"},
    )
    assert first.status_code == 200, first.text
    stamped = first.json()["resolved_at"]
    assert stamped is not None

    replay = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"status": "resolved"},
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["resolved_at"] == stamped


async def test_leaving_acknowledged_clears_its_stamp(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech,
):
    """`acknowledged_at`/`acknowledged_by` are set on the way in and must be
    cleared on the way out — otherwise a defect reverted to `new` keeps a
    populated acknowledged stamp, and this is the only writer of that column
    in the backend, so nothing else would ever clear it."""
    site_id, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Assigned Site"
    )
    await _assign(client, admin_headers, site_id, field_tech.id)

    ack = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"status": "acknowledged"},
    )
    assert ack.status_code == 200, ack.text
    assert ack.json()["acknowledged_at"] is not None
    assert ack.json()["acknowledged_by"] is not None

    back = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"status": "new"},
    )
    assert back.status_code == 200, back.text
    assert back.json()["acknowledged_at"] is None
    assert back.json()["acknowledged_by"] is None


async def test_field_tech_with_no_assignments_is_denied(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech,
):
    """A technician assigned to nothing gets an EMPTY visible-site set, not
    None. An empty collection is exactly the shape that means "no restriction"
    by accident — this pins that it denies."""
    _, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Nobody's Site"
    )
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"status": "resolved"},
    )
    assert r.status_code == 404, r.text


async def test_explicit_null_on_a_forbidden_field_is_refused(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech,
):
    """`model_dump(exclude_unset=True)` keys on set-ness, not on non-None, so
    an explicit null is a real write attempt and must be refused like any
    other."""
    site_id, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Assigned Site"
    )
    await _assign(client, admin_headers, site_id, field_tech.id)

    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"recommended_action": None},
    )
    assert r.status_code == 403, r.text
    assert "recommended_action" in r.json()["error"]["message"]


async def test_field_tech_cannot_reach_a_cip_classified_defect_by_writing(
    client, admin_headers, db, seeded_org, seeded_defect_types, field_tech,
):
    """The write path must apply the SAME NERC CIP gate as the read path.

    field_tech is not in the CIP bypass set, so a BCSI defect 404s on GET.
    Before this was wired, PATCH loaded it anyway and returned the full record
    — classification, GPS, and freshly signed thermal/RGB image URLs — making
    the new write permission a read bypass on the one data class the platform
    treats as restricted.
    """
    from app.db.models import NercCipClassification

    site = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Substation Alpha", "vertical": "substation"},
    )
    assert site.status_code == 201, site.text
    site_id = site.json()["id"]
    await _assign(client, admin_headers, site_id, field_tech.id)

    insp = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={"site_id": site_id, "inspection_date": "2026-09-12T10:00:00Z"},
    )
    dt = seeded_defect_types["hotspot_multi"]
    d = await client.post(
        "/api/v1/defects",
        headers=admin_headers,
        json={
            "inspection_id": insp.json()["id"],
            "defect_type_id": str(dt.id),
            "severity": 4,
            "nerc_cip_classification": NercCipClassification.BCSI.value,
        },
    )
    assert d.status_code == 201, d.text
    defect_id = d.json()["id"]

    # The read path refuses it — this is the behaviour the write must match.
    read = await client.get(
        f"/api/v1/defects/{defect_id}", headers=FIELD_TECH_HEADERS
    )
    assert read.status_code == 404, read.text

    # …and so must the write, with the same 404 rather than a 403.
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"status": "resolved"},
    )
    assert r.status_code == 404, r.text

    # The photo path returns the same full record; it must refuse too.
    p = await client.post(
        f"/api/v1/defects/{defect_id}/photos",
        headers=FIELD_TECH_HEADERS,
        files={"file": ("photo.jpg", b"\xff\xd8\xff\xe0not-a-real-jpeg", "image/jpeg")},
    )
    assert p.status_code == 404, p.text

    # …and the asset path, whose crumbs are bay names and external ids.
    ap = await client.get(
        f"/api/v1/defects/{defect_id}/asset-path", headers=FIELD_TECH_HEADERS
    )
    assert ap.status_code == 404, ap.text


# --------------------------------------------------------------------------
# Unchanged for everyone else
# --------------------------------------------------------------------------

async def test_admin_can_still_change_severity_org_wide(
    client, admin_headers, seeded_org, seeded_defect_types,
):
    """Regression: threading the per-site gate through must not restrict the
    org-wide roles, whose `visible_site_ids` is None."""
    _, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Any Site"
    )
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=admin_headers,
        json={"severity": 2, "status": "work_ordered", "notes": "dispatched"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["severity"] == 2
    assert r.json()["status"] == "work_ordered"


async def test_viewer_still_cannot_write(
    client, admin_headers, viewer_headers, seeded_org, seeded_defect_types,
):
    _, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Any Site"
    )
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=viewer_headers,
        json={"status": "resolved"},
    )
    assert r.status_code == 403, r.text
