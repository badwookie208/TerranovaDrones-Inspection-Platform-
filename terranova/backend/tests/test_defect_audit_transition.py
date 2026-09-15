"""The audit row for a defect write says WHAT happened, not just that a PATCH
landed.

Before this, every `PATCH /defects/{id}` — a technician resolving a finding,
an analyst dismissing one as not real, a notes edit, a refused attempt to
re-grade severity — produced the same row: ``action="update"``, ``extra={}``.
The audit log is the only record of who moved a finding to "not real", and it
could not say that anyone had.

Now the row carries the transition (`status_from` / `status_to`), the fields
that changed, what was *requested* (so a 403 still names the refused field),
and an action derived from the status entered: dismiss / resolve / reopen /
acknowledge / work_order / start_work — "update" when the status did not move.

Every PATCH route that has not opted in keeps the verb-derived default; the
last test pins that.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.db.models import AuditLog, DefectStatus, User, UserRole
from app.middleware.audit import route_audit
from app.services.defect_service import transition_action

FIELD_TECH_HEADERS = {"Authorization": "Bearer dev-fieldtech@test.dev"}


@pytest_asyncio.fixture
async def field_tech(db, seeded_org):
    org, _, _ = seeded_org
    u = User(
        organization_id=org.id,
        clerk_user_id="user_test_fieldtech_audit",
        email="fieldtech@test.dev",
        full_name="Field Tech",
        role=UserRole.FIELD_TECH,
    )
    db.add(u)
    await db.commit()
    await db.refresh(u)
    return u


async def _site_with_defect(client, admin_headers, seeded_defect_types, name):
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
        json={"site_id": site_id, "inspection_date": "2026-09-15T10:00:00Z"},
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


async def _patch_rows(db) -> list[AuditLog]:
    """The defect PATCH rows, oldest first. Setup POSTs write rows too, so
    filter to the method under test."""
    rows = (
        await db.execute(
            select(AuditLog)
            .where(AuditLog.method == "PATCH", AuditLog.resource_type == "defect")
            .order_by(AuditLog.id)
        )
    ).scalars().all()
    return list(rows)


# --------------------------------------------------------------------------
# The transition is on the row
# --------------------------------------------------------------------------

async def test_a_field_resolve_is_recorded_as_a_resolve(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech, db,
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

    rows = await _patch_rows(db)
    assert len(rows) == 1
    row = rows[0]
    assert row.action == "resolve"
    assert str(row.resource_id) == defect_id
    assert row.actor_label == "fieldtech@test.dev"
    assert row.extra == {
        "requested_fields": ["status"],
        "requested_status": "resolved",
        "changed_fields": ["status"],
        "status_from": "new",
        "status_to": "resolved",
    }


async def test_an_office_dismiss_is_recorded_as_a_dismiss(
    client, admin_headers, seeded_org, seeded_defect_types, db,
):
    """The one write that labels a finding "not real" must be findable by
    name. It used to be one of the `update` rows."""
    _, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Any Site"
    )
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=admin_headers,
        json={"status": "dismissed", "notes": "ground glint, not a module"},
    )
    assert r.status_code == 200, r.text

    (row,) = await _patch_rows(db)
    assert row.action == "dismiss"
    assert row.actor_label == "admin@test.dev"
    assert row.extra["status_from"] == "new"
    assert row.extra["status_to"] == "dismissed"
    assert row.extra["changed_fields"] == ["notes", "status"]


async def test_undo_is_recorded_as_a_reopen(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech, db,
):
    site_id, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Assigned Site"
    )
    await _assign(client, admin_headers, site_id, field_tech.id)
    await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS, json={"status": "resolved"},
    )
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS, json={"status": "new"},
    )
    assert r.status_code == 200, r.text

    rows = await _patch_rows(db)
    assert [x.action for x in rows] == ["resolve", "reopen"]
    assert rows[1].extra["status_from"] == "resolved"
    assert rows[1].extra["status_to"] == "new"


async def test_a_notes_only_edit_is_an_update_with_no_transition(
    client, admin_headers, seeded_org, seeded_defect_types, db,
):
    _, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Any Site"
    )
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=admin_headers,
        json={"notes": "checked on site"},
    )
    assert r.status_code == 200, r.text

    (row,) = await _patch_rows(db)
    assert row.action == "update"
    assert row.extra == {
        "requested_fields": ["notes"],
        "changed_fields": ["notes"],
    }
    # No status keys at all — an absent transition is not a transition to
    # something, and a reader must not have to guess.
    assert "status_to" not in row.extra


async def test_a_replayed_resolve_is_not_a_second_resolve(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech, db,
):
    """The offline outbox replays the same write on every sync. The log
    must show the replay (same status both sides) without counting the
    finding as resolved twice."""
    site_id, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Assigned Site"
    )
    await _assign(client, admin_headers, site_id, field_tech.id)
    for _ in range(2):
        r = await client.patch(
            f"/api/v1/defects/{defect_id}",
            headers=FIELD_TECH_HEADERS, json={"status": "resolved"},
        )
        assert r.status_code == 200, r.text

    rows = await _patch_rows(db)
    assert [x.action for x in rows] == ["resolve", "update"]
    assert rows[1].extra["status_from"] == "resolved"
    assert rows[1].extra["status_to"] == "resolved"
    # Written, not changed — the row must not contradict its own from/to.
    assert rows[1].extra["changed_fields"] == []


async def test_a_field_resent_with_its_current_value_is_not_a_change(
    client, admin_headers, seeded_org, seeded_defect_types, db,
):
    _, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Any Site"
    )
    for _ in range(2):
        r = await client.patch(
            f"/api/v1/defects/{defect_id}",
            headers=admin_headers,
            json={"notes": "same note", "status": "acknowledged"},
        )
        assert r.status_code == 200, r.text

    rows = await _patch_rows(db)
    assert rows[0].extra["changed_fields"] == ["notes", "status"]
    assert rows[1].extra["changed_fields"] == []
    assert rows[1].action == "update"


# --------------------------------------------------------------------------
# A refused write still says what was attempted
# --------------------------------------------------------------------------

async def test_a_refused_field_is_named_on_the_403_row(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech, db,
):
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

    (row,) = await _patch_rows(db)
    assert row.status_code == 403
    assert row.action == "update"
    assert row.extra == {"requested_fields": ["severity"]}
    # Nothing changed, so nothing claims to have.
    assert "changed_fields" not in row.extra


async def test_a_refused_status_is_named_on_the_403_row(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech, db,
):
    """A technician trying to set an office dispatch status is exactly the
    event a security reviewer wants to find — by the status attempted."""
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

    (row,) = await _patch_rows(db)
    assert row.extra["requested_status"] == "work_ordered"
    assert "status_to" not in row.extra
    assert row.action == "update"


async def test_an_unassigned_site_404_still_records_the_attempt(
    client, admin_headers, seeded_org, seeded_defect_types, field_tech, db,
):
    _, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Unassigned Site"
    )
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=FIELD_TECH_HEADERS,
        json={"status": "dismissed"},
    )
    assert r.status_code == 404, r.text

    (row,) = await _patch_rows(db)
    assert row.status_code == 404
    assert row.extra == {
        "requested_fields": ["status"],
        "requested_status": "dismissed",
    }


async def test_an_oversized_status_is_refused_not_recorded(
    client, admin_headers, seeded_org, seeded_defect_types, db,
):
    """`requested_status` is the raw client string, so it is bounded at the
    schema — a 422 (not a 500: #855 found that a bound can turn a 422 into a
    500 when its error context does not serialise) and nothing lands in the
    audit row's JSONB beyond the field name."""
    _, defect_id = await _site_with_defect(
        client, admin_headers, seeded_defect_types, "Any Site"
    )
    r = await client.patch(
        f"/api/v1/defects/{defect_id}",
        headers=admin_headers,
        json={"status": "x" * 10_000},
    )
    assert r.status_code == 422, r.text

    (row,) = await _patch_rows(db)
    assert row.status_code == 422
    # Validation refused the body before the route ran: no requested_* keys.
    assert row.extra == {}


# --------------------------------------------------------------------------
# Everything that did not opt in is unchanged
# --------------------------------------------------------------------------

async def test_other_patch_routes_keep_the_verb_default(
    client, admin_headers, seeded_org, db,
):
    create = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "S", "vertical": "solar", "owner": "X", "ac_capacity_mw": 1},
    )
    site_id = create.json()["id"]
    r = await client.patch(
        f"/api/v1/sites/{site_id}", headers=admin_headers, json={"name": "R"},
    )
    assert r.status_code == 200, r.text

    rows = (
        await db.execute(select(AuditLog).where(AuditLog.method == "PATCH"))
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].action == "update"
    assert rows[0].extra == {}


# --------------------------------------------------------------------------
# The pure pieces
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "status_from,status_to,expected",
    [
        ("new", "resolved", "resolve"),
        ("new", "dismissed", "dismiss"),
        ("new", "acknowledged", "acknowledge"),
        ("new", "work_ordered", "work_order"),
        ("work_ordered", "in_progress", "start_work"),
        ("resolved", "new", "reopen"),
        ("dismissed", "new", "reopen"),
        ("resolved", "resolved", "update"),
        ("new", None, "update"),
        (DefectStatus.NEW, DefectStatus.RESOLVED, "resolve"),
    ],
)
def test_transition_action_table(status_from, status_to, expected):
    assert transition_action(status_from, status_to) == expected


def test_every_status_has_an_action():
    """A status added to the enum without an action would KeyError on the
    first write into it — loudly, which is right, but this says so first."""
    for s in DefectStatus:
        assert transition_action("new" if s != DefectStatus.NEW else "resolved", s)


def test_route_audit_merges_extra_and_keeps_action_when_none():
    request = SimpleNamespace(state=SimpleNamespace())
    route_audit(request, None, {"requested_fields": ["status"]})
    assert not hasattr(request.state, "audit_action")
    route_audit(request, "resolve", {"status_to": "resolved"})
    assert request.state.audit_action == "resolve"
    assert request.state.audit_extra == {
        "requested_fields": ["status"],
        "status_to": "resolved",
    }
