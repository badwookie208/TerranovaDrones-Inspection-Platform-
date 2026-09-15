"""Field proposes, office confirms.

A field technician standing at the module may say a finding is not a defect,
a duplicate, or needs another visit — with a reason. That is a PROPOSAL: it
changes nothing the customer sees. An office role confirms it (which is what
moves the status) or rejects it (which stamps the row and leaves the status
alone). The technician can no longer set `dismissed` directly.

Owner decision 2026-09-15. Scoping memo:
docs/scoping/field-assessment-second-signature-2026-09-15.md
"""
from __future__ import annotations

import pytest_asyncio
from sqlalchemy import select

from app.db.models import AuditLog, User, UserRole

FIELD_TECH_HEADERS = {"Authorization": "Bearer dev-fieldtech@test.dev"}


@pytest_asyncio.fixture
async def field_tech(db, seeded_org):
    org, _, _ = seeded_org
    u = User(
        organization_id=org.id,
        clerk_user_id="user_test_fieldtech_fa",
        email="fieldtech@test.dev",
        full_name="Field Tech",
        role=UserRole.FIELD_TECH,
    )
    db.add(u)
    await db.commit()
    await db.refresh(u)
    return u


async def _site(client, admin_headers, name="Assigned Site", vertical="solar"):
    site = await client.post(
        "/api/v1/sites", headers=admin_headers,
        json={"name": name, "vertical": vertical},
    )
    assert site.status_code == 201, site.text
    insp = await client.post(
        "/api/v1/inspections", headers=admin_headers,
        json={"site_id": site.json()["id"], "inspection_date": "2026-09-15T10:00:00Z"},
    )
    assert insp.status_code == 201, insp.text
    return site.json()["id"], insp.json()["id"]


async def _defect(client, admin_headers, seeded_defect_types, inspection_id, **extra):
    dt = seeded_defect_types["hotspot_multi"]
    d = await client.post(
        "/api/v1/defects", headers=admin_headers,
        json={
            "inspection_id": inspection_id,
            "defect_type_id": str(dt.id),
            "severity": 4,
            **extra,
        },
    )
    assert d.status_code == 201, d.text
    return d.json()["id"]


async def _assign(client, admin_headers, site_id, tech_id):
    r = await client.post(
        f"/api/v1/sites/{site_id}/technicians", headers=admin_headers,
        json={"user_id": str(tech_id)},
    )
    assert r.status_code == 204, r.text


@pytest_asyncio.fixture
async def assigned_defect(client, admin_headers, seeded_defect_types, field_tech):
    """(site_id, inspection_id, defect_id) with the technician assigned."""
    site_id, insp_id = await _site(client, admin_headers)
    defect_id = await _defect(client, admin_headers, seeded_defect_types, insp_id)
    await _assign(client, admin_headers, site_id, field_tech.id)
    return site_id, insp_id, defect_id


def _patch(client, headers, defect_id, body):
    return client.patch(f"/api/v1/defects/{defect_id}", headers=headers, json=body)


PROPOSE = {"field_assessment": "not_a_defect", "field_assessment_reason": "ground glint, not a module"}


# --------------------------------------------------------------------------
# The proposal
# --------------------------------------------------------------------------

async def test_a_proposal_changes_nothing_the_customer_sees(
    client, admin_headers, assigned_defect,
):
    """Pinned against the rendered punch-list CSV BYTES, not a re-read of
    `status` — a re-read would compare the output against itself."""
    _, insp_id, defect_id = assigned_defect
    before = await client.get(
        f"/api/v1/inspections/{insp_id}/punch-list.csv", headers=admin_headers
    )
    assert before.status_code == 200, before.text

    r = await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["field_assessment"] == "not_a_defect"
    assert body["field_assessment_reason"] == "ground glint, not a module"
    assert body["field_assessment_by"] is not None
    assert body["field_assessment_at"] is not None
    assert body["field_assessment_review"] is None
    assert body["status"] == "new"
    assert body["resolved_at"] is None
    assert body["dismissed_at"] is None

    after = await client.get(
        f"/api/v1/inspections/{insp_id}/punch-list.csv", headers=admin_headers
    )
    assert after.content == before.content


async def test_a_proposal_without_a_reason_is_refused(client, assigned_defect):
    _, _, defect_id = assigned_defect
    r = await _patch(client, FIELD_TECH_HEADERS, defect_id, {"field_assessment": "duplicate"})
    assert r.status_code == 422, r.text
    r = await _patch(
        client, FIELD_TECH_HEADERS, defect_id,
        {"field_assessment": "duplicate", "field_assessment_reason": "   "},
    )
    assert r.status_code == 422, r.text


async def test_a_reason_without_an_assessment_is_refused(client, assigned_defect):
    _, _, defect_id = assigned_defect
    r = await _patch(
        client, FIELD_TECH_HEADERS, defect_id, {"field_assessment_reason": "orphan"}
    )
    assert r.status_code == 422, r.text
    # …and a reason riding on a withdrawal would be silently dropped.
    r = await _patch(
        client, FIELD_TECH_HEADERS, defect_id,
        {"field_assessment": None, "field_assessment_reason": "orphan"},
    )
    assert r.status_code == 422, r.text


async def test_an_unknown_assessment_value_is_refused(client, assigned_defect):
    _, _, defect_id = assigned_defect
    r = await _patch(
        client, FIELD_TECH_HEADERS, defect_id,
        {"field_assessment": "looks_fine", "field_assessment_reason": "x"},
    )
    assert r.status_code == 422, r.text
    assert "not_a_defect" in r.json()["error"]["message"]


async def test_the_office_cannot_record_a_proposal(client, admin_headers, assigned_defect):
    """Structural, not procedural: the office cannot confirm its own
    proposal because it cannot make one."""
    _, _, defect_id = assigned_defect
    r = await _patch(client, admin_headers, defect_id, PROPOSE)
    assert r.status_code == 403, r.text


async def test_a_replayed_proposal_does_not_move_the_timestamp(client, assigned_defect):
    _, _, defect_id = assigned_defect
    first = await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    assert first.status_code == 200, first.text
    stamped = first.json()["field_assessment_at"]

    replay = await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    assert replay.status_code == 200, replay.text
    assert replay.json()["field_assessment_at"] == stamped


async def test_the_technician_can_withdraw_an_unreviewed_proposal(client, assigned_defect):
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    r = await _patch(client, FIELD_TECH_HEADERS, defect_id, {"field_assessment": None})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["field_assessment"] is None
    assert body["field_assessment_reason"] is None
    assert body["field_assessment_by"] is None
    assert body["field_assessment_at"] is None


async def test_the_technician_cannot_dismiss_and_cannot_review(
    client, assigned_defect,
):
    _, _, defect_id = assigned_defect
    r = await _patch(client, FIELD_TECH_HEADERS, defect_id, {"status": "dismissed"})
    assert r.status_code == 403, r.text
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    r = await _patch(
        client, FIELD_TECH_HEADERS, defect_id, {"field_assessment_review": "confirmed"}
    )
    assert r.status_code == 403, r.text
    # The generic writable-fields gate is what fires; the in-service 403 is
    # unreachable through the API and this pins the gate, not that branch.
    assert r.json()["error"]["message"] == (
        "Your role may not change: field_assessment_review"
    )


async def test_resolving_with_a_pending_proposal_is_a_conflict(client, assigned_defect):
    """The two claims contradict each other; withdraw first."""
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    r = await _patch(client, FIELD_TECH_HEADERS, defect_id, {"status": "resolved"})
    assert r.status_code == 409, r.text

    await _patch(client, FIELD_TECH_HEADERS, defect_id, {"field_assessment": None})
    r = await _patch(client, FIELD_TECH_HEADERS, defect_id, {"status": "resolved"})
    assert r.status_code == 200, r.text


# --------------------------------------------------------------------------
# The second signature
# --------------------------------------------------------------------------

async def test_confirming_not_a_defect_is_what_dismisses_it(
    client, admin_headers, seeded_org, assigned_defect,
):
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)

    r = await _patch(client, admin_headers, defect_id, {"field_assessment_review": "confirmed"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "dismissed"
    assert body["field_assessment_review"] == "confirmed"
    assert body["field_assessment_reviewed_by"] is not None
    assert body["field_assessment_reviewed_at"] is not None
    # Two different people signed: the proposer and the confirmer.
    assert body["dismissed_by"] == body["field_assessment_reviewed_by"]
    assert body["dismissed_by"] != body["field_assessment_by"]
    assert body["dismissed_at"] is not None
    # The proposal is kept as the record of WHY.
    assert body["field_assessment"] == "not_a_defect"
    assert body["field_assessment_reason"] == "ground glint, not a module"


async def test_confirming_needs_revisit_sends_it_back_out(
    client, admin_headers, assigned_defect,
):
    _, _, defect_id = assigned_defect
    await _patch(
        client, FIELD_TECH_HEADERS, defect_id,
        {"field_assessment": "needs_revisit", "field_assessment_reason": "array was de-energised"},
    )
    r = await _patch(client, admin_headers, defect_id, {"field_assessment_review": "confirmed"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "work_ordered"
    assert r.json()["dismissed_at"] is None


async def test_rejecting_leaves_the_status_alone_and_freezes_the_proposal(
    client, admin_headers, assigned_defect,
):
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    r = await _patch(client, admin_headers, defect_id, {"field_assessment_review": "rejected"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "new"
    assert body["field_assessment_review"] == "rejected"
    assert body["field_assessment"] == "not_a_defect"  # kept as history

    # The technician can neither withdraw nor replace a reviewed proposal…
    r = await _patch(client, FIELD_TECH_HEADERS, defect_id, {"field_assessment": None})
    assert r.status_code == 409, r.text
    r = await _patch(
        client, FIELD_TECH_HEADERS, defect_id,
        {"field_assessment": "duplicate", "field_assessment_reason": "same module as #12"},
    )
    assert r.status_code == 409, r.text
    # …but resolving is fine: the office said the finding is real.
    r = await _patch(client, FIELD_TECH_HEADERS, defect_id, {"status": "resolved"})
    assert r.status_code == 200, r.text


async def test_the_office_can_clear_a_review_to_allow_a_new_proposal(
    client, admin_headers, assigned_defect,
):
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    await _patch(client, admin_headers, defect_id, {"field_assessment_review": "rejected"})
    r = await _patch(client, admin_headers, defect_id, {"field_assessment": None})
    assert r.status_code == 200, r.text
    body = r.json()
    # Every stamp goes with it — a row must never read "reviewed by X" with
    # nothing on it to have been reviewed.
    for key in (
        "field_assessment", "field_assessment_by", "field_assessment_at",
        "field_assessment_reason", "field_assessment_review",
        "field_assessment_reviewed_by", "field_assessment_reviewed_at",
    ):
        assert body[key] is None, key
    r = await _patch(
        client, FIELD_TECH_HEADERS, defect_id,
        {"field_assessment": "duplicate", "field_assessment_reason": "same module as #12"},
    )
    assert r.status_code == 200, r.text


async def test_reviewing_nothing_is_a_conflict(client, admin_headers, assigned_defect):
    _, _, defect_id = assigned_defect
    r = await _patch(client, admin_headers, defect_id, {"field_assessment_review": "confirmed"})
    assert r.status_code == 409, r.text


async def test_a_review_may_not_carry_its_own_status(client, admin_headers, assigned_defect):
    """Confirming decides the status; a caller sending both could make the
    row say 'confirmed not a defect' beside 'resolved'."""
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    r = await _patch(
        client, admin_headers, defect_id,
        {"field_assessment_review": "confirmed", "status": "resolved"},
    )
    assert r.status_code == 409, r.text


async def test_leaving_dismissed_clears_the_second_signature(
    client, admin_headers, seeded_org, seeded_defect_types,
):
    _, insp_id = await _site(client, admin_headers, "Any Site")
    defect_id = await _defect(client, admin_headers, seeded_defect_types, insp_id)
    r = await _patch(client, admin_headers, defect_id, {"status": "dismissed"})
    assert r.status_code == 200, r.text
    assert r.json()["dismissed_by"] is not None
    r = await _patch(client, admin_headers, defect_id, {"status": "new"})
    assert r.json()["dismissed_by"] is None
    assert r.json()["dismissed_at"] is None


# --------------------------------------------------------------------------
# Gates, queue, audit
# --------------------------------------------------------------------------

async def test_the_site_and_cip_gates_apply_to_a_proposal(
    client, admin_headers, seeded_defect_types, field_tech,
):
    # Unassigned site: 404, indistinguishable from not existing.
    _, insp_id = await _site(client, admin_headers, "Unassigned Site")
    defect_id = await _defect(client, admin_headers, seeded_defect_types, insp_id)
    r = await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    assert r.status_code == 404, r.text

    # Assigned substation site, uncleared (NULL-classified) defect: 404 too.
    site_id, insp_id = await _site(client, admin_headers, "Substation Alpha", "substation")
    await _assign(client, admin_headers, site_id, field_tech.id)
    defect_id = await _defect(client, admin_headers, seeded_defect_types, insp_id)
    r = await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    assert r.status_code == 404, r.text


async def test_the_office_queue_lists_only_pending_proposals(
    client, admin_headers, seeded_defect_types, field_tech,
):
    site_id, insp_id = await _site(client, admin_headers)
    await _assign(client, admin_headers, site_id, field_tech.id)
    pending = await _defect(client, admin_headers, seeded_defect_types, insp_id)
    reviewed = await _defect(client, admin_headers, seeded_defect_types, insp_id)
    confirmed = await _defect(client, admin_headers, seeded_defect_types, insp_id)
    untouched = await _defect(client, admin_headers, seeded_defect_types, insp_id)
    await _patch(client, FIELD_TECH_HEADERS, pending, PROPOSE)
    await _patch(client, FIELD_TECH_HEADERS, reviewed, PROPOSE)
    await _patch(client, admin_headers, reviewed, {"field_assessment_review": "rejected"})
    await _patch(client, FIELD_TECH_HEADERS, confirmed, PROPOSE)
    await _patch(client, admin_headers, confirmed, {"field_assessment_review": "confirmed"})

    r = await client.get(
        "/api/v1/defects", headers=admin_headers,
        params={"pending_field_assessment": "true"},
    )
    assert r.status_code == 200, r.text
    ids = {d["id"] for d in r.json()["items"]}
    assert ids == {pending}
    assert r.json()["total"] == 1

    everything = await client.get("/api/v1/defects", headers=admin_headers)
    assert {d["id"] for d in everything.json()["items"]} == {
        pending, reviewed, confirmed, untouched,
    }


async def test_the_audit_rows_name_the_proposal_and_the_confirmation(
    client, admin_headers, assigned_defect, db,
):
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    await _patch(client, admin_headers, defect_id, {"field_assessment_review": "confirmed"})

    rows = (
        await db.execute(
            select(AuditLog)
            .where(AuditLog.method == "PATCH", AuditLog.resource_type == "defect")
            .order_by(AuditLog.id)
        )
    ).scalars().all()
    assert [r.action for r in rows] == ["field_assess", "dismiss"]
    assert rows[0].extra["field_assessment_from"] is None
    assert rows[0].extra["field_assessment_to"] == "not_a_defect"
    assert rows[0].extra["changed_fields"] == ["field_assessment"]
    assert rows[1].extra["field_assessment_review"] == "confirmed"
    assert rows[1].extra["status_from"] == "new"
    assert rows[1].extra["status_to"] == "dismissed"
    assert rows[1].actor_label == "admin@test.dev"


async def _rows(db):
    rows = (
        await db.execute(
            select(AuditLog)
            .where(AuditLog.method == "PATCH", AuditLog.resource_type == "defect")
            .order_by(AuditLog.id)
        )
    ).scalars().all()
    return list(rows)


async def test_withdraw_and_reject_are_named_on_their_audit_rows(
    client, admin_headers, seeded_defect_types, field_tech, db,
):
    site_id, insp_id = await _site(client, admin_headers)
    await _assign(client, admin_headers, site_id, field_tech.id)
    withdrawn = await _defect(client, admin_headers, seeded_defect_types, insp_id)
    rejected = await _defect(client, admin_headers, seeded_defect_types, insp_id)

    await _patch(client, FIELD_TECH_HEADERS, withdrawn, PROPOSE)
    await _patch(client, FIELD_TECH_HEADERS, withdrawn, {"field_assessment": None})
    await _patch(client, FIELD_TECH_HEADERS, rejected, PROPOSE)
    await _patch(client, admin_headers, rejected, {"field_assessment_review": "rejected"})

    rows = await _rows(db)
    assert [r.action for r in rows] == [
        "field_assess", "withdraw_assessment", "field_assess", "review_assessment",
    ]
    assert rows[1].extra["field_assessment_from"] == "not_a_defect"
    assert rows[1].extra["field_assessment_to"] is None
    assert rows[3].extra["field_assessment_review_from"] is None
    assert rows[3].extra["field_assessment_review"] == "rejected"
    assert rows[3].extra["changed_fields"] == ["field_assessment_review"]
    assert "status_to" not in rows[3].extra


# --------------------------------------------------------------------------
# Corners the reviewers found
# --------------------------------------------------------------------------

async def test_a_reason_correction_while_pending_is_audited_by_name(
    client, assigned_defect, db,
):
    """A corrected reason is a change; it must not land as `update` / `[]`
    (the very row shape #861 was written to end). The text itself stays out
    of the audit row — it can be free text on a BCSI row."""
    _, _, defect_id = assigned_defect
    first = await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    stamped = first.json()["field_assessment_at"]
    r = await _patch(
        client, FIELD_TECH_HEADERS, defect_id,
        {"field_assessment": "not_a_defect", "field_assessment_reason": "actually a cracked cover glass"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["field_assessment_reason"] == "actually a cracked cover glass"
    assert r.json()["field_assessment_at"] == stamped

    rows = await _rows(db)
    assert rows[1].action == "field_assess"
    assert rows[1].extra["changed_fields"] == ["field_assessment_reason"]
    assert "cracked" not in str(rows[1].extra)


async def test_a_reason_cannot_change_after_the_office_reviewed_it(
    client, admin_headers, assigned_defect,
):
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    await _patch(client, admin_headers, defect_id, {"field_assessment_review": "rejected"})
    r = await _patch(
        client, FIELD_TECH_HEADERS, defect_id,
        {"field_assessment": "not_a_defect", "field_assessment_reason": "the office is wrong"},
    )
    assert r.status_code == 409, r.text
    check = await client.get(f"/api/v1/defects/{defect_id}", headers=admin_headers)
    assert check.json()["field_assessment_reason"] == "ground glint, not a module"


async def test_the_technician_cannot_reopen_an_office_dismissal(
    client, admin_headers, assigned_defect,
):
    """The second signature works in both directions: once the office has
    retired a finding, one tap must not launder "not real" into "fixed"."""
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    await _patch(client, admin_headers, defect_id, {"field_assessment_review": "confirmed"})
    for target in ("resolved", "new", "acknowledged"):
        r = await _patch(client, FIELD_TECH_HEADERS, defect_id, {"status": target})
        assert r.status_code == 409, (target, r.text)
    check = await client.get(f"/api/v1/defects/{defect_id}", headers=admin_headers)
    assert check.json()["status"] == "dismissed"
    assert check.json()["dismissed_by"] is not None


async def test_a_dispatched_job_can_still_be_closed_out_from_the_field(
    client, admin_headers, assigned_defect,
):
    """The reopen guard must not break the app's whole purpose."""
    _, _, defect_id = assigned_defect
    await _patch(client, admin_headers, defect_id, {"status": "work_ordered"})
    r = await _patch(client, FIELD_TECH_HEADERS, defect_id, {"status": "resolved"})
    assert r.status_code == 200, r.text


async def test_a_replayed_confirmation_may_not_carry_a_status_either(
    client, admin_headers, assigned_defect,
):
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    await _patch(client, admin_headers, defect_id, {"field_assessment_review": "confirmed"})
    r = await _patch(
        client, admin_headers, defect_id,
        {"field_assessment_review": "confirmed", "status": "resolved"},
    )
    assert r.status_code == 409, r.text
    check = await client.get(f"/api/v1/defects/{defect_id}", headers=admin_headers)
    assert check.json()["status"] == "dismissed"


async def test_a_review_is_final_until_cleared(client, admin_headers, assigned_defect):
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    first = await _patch(client, admin_headers, defect_id, {"field_assessment_review": "confirmed"})
    stamped = first.json()["field_assessment_reviewed_at"]
    # Flipping it would leave a dismissal that only existed because of it.
    r = await _patch(client, admin_headers, defect_id, {"field_assessment_review": "rejected"})
    assert r.status_code == 409, r.text
    # A replay of the same answer is a no-op.
    r = await _patch(client, admin_headers, defect_id, {"field_assessment_review": "confirmed"})
    assert r.status_code == 200, r.text
    assert r.json()["field_assessment_reviewed_at"] == stamped


async def test_proposing_on_a_resolved_finding_is_a_conflict(client, assigned_defect):
    """The mirror of resolve-with-pending: the same contradiction reached
    from the other side."""
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, {"status": "resolved"})
    r = await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    assert r.status_code == 409, r.text
    await _patch(client, FIELD_TECH_HEADERS, defect_id, {"status": "new"})
    r = await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    assert r.status_code == 200, r.text


async def test_clearing_a_confirmed_assessment_needs_the_status_moved_first(
    client, admin_headers, assigned_defect, db,
):
    """A confirmed "not a defect" is the recorded WHY of a dismissal that
    stands; it cannot be erased from under it."""
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    await _patch(client, admin_headers, defect_id, {"field_assessment_review": "confirmed"})
    r = await _patch(client, admin_headers, defect_id, {"field_assessment": None})
    assert r.status_code == 409, r.text
    r = await _patch(client, admin_headers, defect_id, {"field_assessment_review": None})
    assert r.status_code == 409, r.text

    # The office reopens it, and only then may the record be cleared —
    # with the erased review named on the audit row.
    r = await _patch(client, admin_headers, defect_id, {"status": "new"})
    assert r.status_code == 200, r.text
    assert r.json()["dismissed_by"] is None
    r = await _patch(client, admin_headers, defect_id, {"field_assessment": None})
    assert r.status_code == 200, r.text
    last = (await _rows(db))[-1]
    assert last.action == "withdraw_assessment"
    assert last.extra["field_assessment_review_from"] == "confirmed"
    assert last.extra["field_assessment_review"] is None
    assert last.extra["changed_fields"] == ["field_assessment", "field_assessment_review"]


async def test_un_reviewing_a_rejection_returns_it_to_the_queue(
    client, admin_headers, assigned_defect,
):
    _, _, defect_id = assigned_defect
    await _patch(client, FIELD_TECH_HEADERS, defect_id, PROPOSE)
    await _patch(client, admin_headers, defect_id, {"field_assessment_review": "rejected"})
    r = await _patch(client, admin_headers, defect_id, {"field_assessment_review": None})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["field_assessment_review"] is None
    assert body["field_assessment_reviewed_by"] is None
    assert body["field_assessment_reviewed_at"] is None
    assert body["field_assessment"] == "not_a_defect"
    assert body["field_assessment_reason"] == "ground glint, not a module"
    queue = await client.get(
        "/api/v1/defects", headers=admin_headers,
        params={"pending_field_assessment": "true"},
    )
    assert {d["id"] for d in queue.json()["items"]} == {defect_id}


async def test_the_office_queue_index_exists_with_its_predicate(db):
    """CI's drift guard checks the index by NAME only; the predicate is a
    hand check everywhere else, so pin it here against the live catalog."""
    from sqlalchemy import text as sql

    indexdef = (
        await db.execute(sql(
            "SELECT indexdef FROM pg_indexes "
            "WHERE indexname = 'idx_defects_field_assessment_pending'"
        ))
    ).scalar_one()
    assert "field_assessment IS NOT NULL" in indexdef
    assert "field_assessment_review IS NULL" in indexdef
