"""Deleting an organization must not destroy its invoices or its audit trail.

🔴 THE DEFECT. `DELETE /api/v1/organizations/{id}` cascaded to seven tables. Five
hold operational data that can be re-derived. Two do not:

    CASCADE    audit_log.organization_id      <- the trail explaining what happened
    CASCADE    invoices.organization_id       <- the financial record

⚠️ AND THE DELETE ERASED ITS OWN RECORD. `AuditMiddleware` writes its row AFTER
the response, using `organization_id = user.organization_id` — the org just
deleted. That insert violated the FK and was swallowed by the middleware's
`except Exception: log.warning(...)`. So the most destructive call in the API
produced no audit entry at all, and could not, by construction.

Migration 0031 makes both foreign keys RESTRICT; the service refuses first so
the answer names what is being retained.

🔑 TWO LAYERS, TESTED SEPARATELY, as with the invoice constraint: the service
counts and explains, the FK is what makes it true.
`test_the_database_itself_refuses` bypasses the service entirely, so it fails if
0031 did not run even while the Python check still passes.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db.models import Invoice


async def _audit_rows(db, org_id, method: str | None = None) -> int:
    sql = "SELECT count(*) FROM audit_log WHERE organization_id = :o"
    params = {"o": org_id}
    if method is not None:
        sql += " AND method = :m"
        params["m"] = method
    return (await db.execute(text(sql), params)).scalar_one()


# --------------------------------------------------------------------------- #
# The refusal, and what it says                                                #
# --------------------------------------------------------------------------- #


async def test_an_org_with_invoices_is_not_deleted(
    client, seeded_org, staff_headers, db
):
    """🔴 THE DEFECT. This used to return 204 and take the invoices with it."""
    org, _, _ = seeded_org
    db.add(Invoice(organization_id=org.id, amount_total_usd=Decimal("2100.00"),
                   status="sent"))
    await db.commit()

    r = await client.delete(f"/api/v1/organizations/{org.id}",
                            headers=staff_headers)
    assert r.status_code == 409, r.text
    message = r.json()["error"]["message"]
    assert "1 invoice" in message, message
    assert org.name in message, message

    # The org and its invoice are both still there.
    assert (
        await db.execute(
            text("SELECT count(*) FROM invoices WHERE organization_id = :o"),
            {"o": org.id},
        )
    ).scalar_one() == 1


async def test_an_org_with_audit_history_is_not_deleted(
    client, seeded_org, staff_headers, db
):
    """The audit trail is evidence. Deleting the tenant must not delete it."""
    org, _, _ = seeded_org
    # Any audited mutation writes a row scoped to the caller's org.
    patched = await client.patch(
        f"/api/v1/organizations/{org.id}",
        headers=staff_headers,
        json={"name": "Renamed Org"},
    )
    assert patched.status_code == 200, patched.text
    assert await _audit_rows(db, org.id) >= 1, "no audit history to test against"

    r = await client.delete(f"/api/v1/organizations/{org.id}",
                            headers=staff_headers)
    assert r.status_code == 409, r.text
    assert "audit entr" in r.json()["error"]["message"]


async def test_the_refusal_names_both_when_both_exist(
    client, seeded_org, staff_headers, db
):
    """Listing only the first blocker means a second refusal after the operator
    clears it — say everything at once."""
    org, _, _ = seeded_org
    db.add(Invoice(organization_id=org.id, amount_total_usd=Decimal("10.00"),
                   status="sent"))
    await db.commit()
    await client.patch(f"/api/v1/organizations/{org.id}", headers=staff_headers,
                       json={"name": "Renamed Org"})

    r = await client.delete(f"/api/v1/organizations/{org.id}",
                            headers=staff_headers)
    assert r.status_code == 409, r.text
    message = r.json()["error"]["message"]
    assert "invoice" in message and "audit entr" in message, message


async def test_an_org_with_neither_still_deletes(client, seeded_org, staff_headers):
    """⚠️ GUARDS THE GUARD. The fix must refuse only what has to be retained; an
    org carrying neither still deletes, cascading its sites and users as before.
    Without this, "refuse everything" would pass every test above."""
    org, _, _ = seeded_org
    r = await client.delete(f"/api/v1/organizations/{org.id}",
                            headers=staff_headers)
    assert r.status_code == 204, r.text


# --------------------------------------------------------------------------- #
# The database layer — the service is bypassed entirely                        #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("table", ["invoices", "audit_log"])
async def test_the_database_itself_refuses(db, seeded_org, table):
    """⚠️ This is the test that tells a missing MIGRATION apart from a working
    Python check. It deletes the org straight through SQL, so it fails if 0031
    did not run even while every test above still passes."""
    org, _, _ = seeded_org
    if table == "invoices":
        db.add(Invoice(organization_id=org.id, amount_total_usd=Decimal("1.00"),
                       status="sent"))
    else:
        await db.execute(
            text(
                "INSERT INTO audit_log (organization_id, actor_type, method, "
                "path, action, status_code, extra) "
                "VALUES (:o, 'user', 'POST', '/x', 'create', 201, '{}'::jsonb)"
            ),
            {"o": org.id},
        )
    await db.commit()

    # RESTRICT is checked as the statement runs, not deferred to COMMIT — so
    # the raise happens here, on the DELETE itself.
    with pytest.raises(IntegrityError) as exc:
        await db.execute(
            text("DELETE FROM organizations WHERE id = :o"), {"o": org.id}
        )
    assert table in str(exc.value), str(exc.value)
    await db.rollback()


# --------------------------------------------------------------------------- #
# The action is now auditable — it was not before                              #
# --------------------------------------------------------------------------- #


async def test_the_refused_delete_is_itself_audited(
    client, seeded_org, staff_headers, db
):
    """⭐ THE POINT OF THE WHOLE CHANGE. Previously a successful org delete wrote
    NO audit row: the middleware records after the response, with the org id
    that no longer exists, so the insert violated the FK and was swallowed. The
    single most destructive call in the API left no trace of itself.

    Now the org survives the request, so the entry lands."""
    org, _, _ = seeded_org
    db.add(Invoice(organization_id=org.id, amount_total_usd=Decimal("5.00"),
                   status="sent"))
    await db.commit()

    before = await _audit_rows(db, org.id, "DELETE")
    r = await client.delete(f"/api/v1/organizations/{org.id}",
                            headers=staff_headers)
    assert r.status_code == 409

    after = await _audit_rows(db, org.id, "DELETE")
    assert after == before + 1, (
        "the attempted deletion of a tenant was not recorded in the audit log"
    )


async def test_a_successful_delete_is_STILL_not_audited(
    client, seeded_org, staff_headers, db
):
    """⚠️ CHARACTERISATION TEST — this pins a KNOWN REMAINING HOLE, not a fix.

    When an org carries neither invoices nor audit history it still deletes, and
    the middleware's after-the-response write still cannot reference the gone
    org, so that deletion is still unrecorded. The window is now narrow (only a
    tenant that never did anything), but it is not closed.

    Closing it means the audit write no longer depending on the org row — its
    own PR. If someone fixes it, this test fails and should be replaced by the
    positive assertion."""
    org, _, _ = seeded_org
    org_id = org.id

    r = await client.delete(f"/api/v1/organizations/{org_id}",
                            headers=staff_headers)
    assert r.status_code == 204, r.text
    assert await _audit_rows(db, org_id) == 0, (
        "the hole closed — replace this test with the positive assertion"
    )
