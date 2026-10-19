"""A quote may carry at most one LIVE invoice.

🔴 THE DEFECT. `POST /api/v1/invoices/from-quote/{id}` had no idea whether it
had already run. A second call raised a second payable invoice for the same
quote — same org, same total, nothing on either one referencing the other. The
customer is billed twice and the only way to notice is to read the list.

🔑 WHY "LIVE" AND NOT "EVER". Voiding is how a mistaken invoice is cancelled;
you do not delete it. An absolute `UNIQUE (quote_id)` would let one misclick
strand the quote forever and force a hand-built replacement carrying no
`quote_id` — no longer linked to what the customer signed. Migration 0030's
index therefore excludes voided rows, and `test_voiding_lets_the_quote_be_
reissued` is the test that pins that choice down.

⚠️ TWO LAYERS, TESTED SEPARATELY. The service does a SELECT first so the answer
names which invoice already exists; the partial unique index is what actually
makes a duplicate impossible, including under a race the SELECT loses.
`test_the_database_itself_refuses_a_second_live_invoice` bypasses the service
entirely, so it fails if the index is missing even while the Python check still
passes — the two would otherwise be indistinguishable.
"""
from __future__ import annotations

import asyncio
import importlib.util
import pathlib
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db.models import Invoice, Quote
from app.db.session import AsyncSessionLocal
from app.services import invoice_service

_QUOTE_BODY = {
    "customer_name": "Acme Solar",
    "customer_email": "buyer@acme.com",
    "customer_location": "West Texas",
    "inputs": {
        "vertical": "solar",
        "mw": 10,
        "inspections_per_year": 2,
        "travel_distance_miles": 100,
    },
}


async def _accepted_quote(client, staff_headers, admin_headers, org_id):
    c = await client.post(
        "/api/v1/quotes",
        headers=staff_headers,
        json={**_QUOTE_BODY, "organization_id": str(org_id)},
    )
    assert c.status_code == 201, c.text
    qid = c.json()["id"]
    s = await client.patch(
        f"/api/v1/quotes/{qid}", headers=staff_headers, json={"status": "sent"}
    )
    assert s.status_code == 200, s.text
    a = await client.post(
        f"/api/v1/quotes/mine/{qid}/accept",
        headers=admin_headers,
        json={"signature_name": "Jane Buyer"},
    )
    assert a.status_code == 200, a.text
    return qid


async def _bare_quote(db, org_id) -> int:
    """An accepted quote row straight through the ORM. The DB-layer tests below
    need a quote to hang invoices off, but not the create/send/accept round
    trip — and going through the model rather than raw SQL keeps the column
    defaults (`created_at`, `status`) honest."""
    q = Quote(
        customer_name="Acme",
        customer_email="a@b.com",
        customer_location="TX",
        vertical="solar",
        inputs={},
        tier_base_amount_usd=Decimal("100.00"),
        total_amount_usd=Decimal("100.00"),
        status="accepted",
        expires_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
        organization_id=org_id,
    )
    db.add(q)
    await db.commit()
    return q.id


# --------------------------------------------------------------------------- #
# The service layer — a refusal that says which invoice already exists         #
# --------------------------------------------------------------------------- #


async def test_second_from_quote_is_refused_and_names_the_existing_invoice(
    client, seeded_org, staff_headers, admin_headers
):
    """🔴 THE DEFECT ITSELF. The second call used to return 201 and a second
    payable invoice."""
    org, _, _ = seeded_org
    qid = await _accepted_quote(client, staff_headers, admin_headers, org.id)

    first = await client.post(
        f"/api/v1/invoices/from-quote/{qid}", headers=staff_headers
    )
    assert first.status_code == 201, first.text
    number = first.json()["number"]

    second = await client.post(
        f"/api/v1/invoices/from-quote/{qid}", headers=staff_headers
    )
    assert second.status_code == 409, second.text
    # Naming the invoice is the point — "already invoiced" alone leaves staff
    # hunting through the list for which one. (Errors come back in the
    # app/middleware/errors.py envelope, not FastAPI's bare `detail`.)
    message = second.json()["error"]["message"]
    assert number in message, message
    assert "void" in message.lower(), message

    listed = await client.get("/api/v1/invoices", headers=staff_headers)
    for_quote = [i for i in listed.json()["items"] if i["quote_id"] == qid]
    assert len(for_quote) == 1, f"the customer has {len(for_quote)} invoices"


async def test_voiding_lets_the_quote_be_reissued(
    client, seeded_org, staff_headers, admin_headers
):
    """🔑 THE REASON THE INDEX IS PARTIAL. Void the mistake, issue the
    correction — and the correction still carries `quote_id`, so it stays tied
    to what the customer signed."""
    org, _, _ = seeded_org
    qid = await _accepted_quote(client, staff_headers, admin_headers, org.id)

    first = (
        await client.post(
            f"/api/v1/invoices/from-quote/{qid}", headers=staff_headers
        )
    ).json()

    voided = await client.patch(
        f"/api/v1/invoices/{first['id']}",
        headers=staff_headers,
        json={"status": "void"},
    )
    assert voided.status_code == 200, voided.text

    again = await client.post(
        f"/api/v1/invoices/from-quote/{qid}", headers=staff_headers
    )
    assert again.status_code == 201, again.text
    assert again.json()["id"] != first["id"]
    assert again.json()["quote_id"] == qid


async def test_a_quote_never_invoiced_is_unaffected(
    client, seeded_org, staff_headers, admin_headers
):
    """Guards the guard: the check must refuse only the SECOND call."""
    org, _, _ = seeded_org
    qid = await _accepted_quote(client, staff_headers, admin_headers, org.id)
    r = await client.post(
        f"/api/v1/invoices/from-quote/{qid}", headers=staff_headers
    )
    assert r.status_code == 201, r.text


# --------------------------------------------------------------------------- #
# The database layer — the service is bypassed entirely                        #
# --------------------------------------------------------------------------- #


async def test_the_database_itself_refuses_a_second_live_invoice(db, seeded_org):
    """⚠️ This is the test that can tell a missing INDEX apart from a working
    Python check. It never touches the service, so it fails if migration 0030
    did not run even while every test above still passes."""
    org, _, _ = seeded_org
    db.add(Invoice(organization_id=org.id, quote_id=None,
                   amount_total_usd=Decimal("100.00"), status="sent"))
    await db.commit()

    quote_id = await _bare_quote(db, org.id)

    db.add(Invoice(organization_id=org.id, quote_id=quote_id,
                   amount_total_usd=Decimal("100.00"), status="sent"))
    await db.commit()

    db.add(Invoice(organization_id=org.id, quote_id=quote_id,
                   amount_total_usd=Decimal("100.00"), status="draft"))
    with pytest.raises(IntegrityError) as exc:
        await db.commit()
    assert "uq_invoices_quote_id_live" in str(exc.value)
    await db.rollback()


async def test_voided_invoices_neither_block_nor_collide(db, seeded_org):
    """The predicate excludes voided rows, so a quote may accumulate any number
    of them alongside its one live invoice. If this fails, the index predicate
    is wrong in the direction that strands quotes."""
    org, _, _ = seeded_org
    quote_id = await _bare_quote(db, org.id)

    for status in ("void", "void", "void", "sent"):
        db.add(Invoice(organization_id=org.id, quote_id=quote_id,
                       amount_total_usd=Decimal("100.00"), status=status))
    await db.commit()  # must not raise

    n = (
        await db.execute(
            text("SELECT count(*) FROM invoices WHERE quote_id = :q"),
            {"q": quote_id},
        )
    ).scalar_one()
    assert n == 4


async def test_a_screening_quote_invoices_as_thermal_screening(db, seeded_org):
    """The invoice's residual row repeats the base-line wording the customer
    saw on the quote; for a screening quote that is not 'Inspection program'."""
    org, _, _ = seeded_org
    q = Quote(
        customer_name="Acme", customer_email="a@b.com", customer_location="TX",
        vertical="solar",
        inputs={"vertical": "solar", "service": "screening", "mw": 3.11,
                "inspections_per_year": 1, "travel_distance_miles": 0},
        tier_base_amount_usd=Decimal("2800.00"), total_amount_usd=Decimal("2800.00"),
        status="accepted", expires_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
        organization_id=org.id,
    )
    db.add(q)
    await db.commit()
    inv = await invoice_service.create_from_quote(db, q.id, created_by=None)
    labels = [li.label for li in sorted(inv.line_items, key=lambda li: li.position)]
    assert labels == ["Thermal screening — base"]


async def test_manual_invoices_without_a_quote_are_unaffected(db, seeded_org):
    """`quote_id` is nullable — invoices raised by hand must stay unlimited."""
    org, _, _ = seeded_org
    for _ in range(3):
        db.add(Invoice(organization_id=org.id, quote_id=None,
                       amount_total_usd=Decimal("10.00"), status="sent"))
    await db.commit()  # must not raise


# --------------------------------------------------------------------------- #
# The race the SELECT loses                                                    #
# --------------------------------------------------------------------------- #


async def test_two_simultaneous_requests_produce_one_invoice(db, seeded_org):
    """The service's pre-check cannot win this: under READ COMMITTED both
    sessions SELECT before either commits, so both see no invoice and both
    insert. The index is what decides it — one commits, the other blocks on the
    index and then fails.

    Asserted on the ROW COUNT, not just the exception: an exception with two
    rows behind it would be the same double bill wearing an error message."""
    org, _, _ = seeded_org
    quote_id = await _bare_quote(db, org.id)

    async def issue():
        async with AsyncSessionLocal() as s:
            try:
                await invoice_service.create_from_quote(
                    s, quote_id, created_by=None
                )
                return "created"
            except HTTPException as exc:
                return exc.status_code

    outcomes = await asyncio.gather(issue(), issue())

    assert "created" in outcomes, outcomes
    assert 409 in outcomes, f"both requests succeeded: {outcomes}"

    n = (
        await db.execute(
            text(
                "SELECT count(*) FROM invoices "
                "WHERE quote_id = :q AND status <> 'void'"
            ),
            {"q": quote_id},
        )
    ).scalar_one()
    assert n == 1, f"the customer has {n} live invoices"


# --------------------------------------------------------------------------- #
# The migration's refusal to run on a database that already has duplicates     #
# --------------------------------------------------------------------------- #


def _migration_predicate() -> str:
    """Load 0030's PREDICATE from the file itself, so this test moves with it
    rather than restating it. Migration modules are not importable by name —
    they are not a package — so it goes by path."""
    path = (
        pathlib.Path(__file__).resolve().parent.parent
        / "alembic" / "versions" / "0030_one_live_invoice_per_quote.py"
    )
    spec = importlib.util.spec_from_file_location("_m0030", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.PREDICATE


async def _probe(db, rows: list[tuple[int, str]]) -> list:
    """Run 0030's duplicate-detection query over `rows` in a TEMP table.

    ⚠️ AN EARLIER VERSION OF THIS TEST DROPPED THE REAL INDEX and relied on a
    rollback to put it back. That is the wrong shape for a guard: if the restore
    ever failed, the constraint would silently vanish for the rest of the
    session and nothing else in the suite checks for it — the test would have
    disabled the very thing it exists to protect.

    A temp table is connection-local and dies with the session, so no shared
    schema is touched. The predicate only mentions `quote_id` and `status`, so
    it runs here completely unchanged — which is the whole point: the string
    under test is the string that ships in the migration."""
    predicate = _migration_predicate()
    # Dropped up front, not on commit: a test calls this several times inside
    # one transaction, and ON COMMIT DROP would not have fired between them.
    await db.execute(text("DROP TABLE IF EXISTS dup_probe"))
    await db.execute(
        text(
            "CREATE TEMP TABLE dup_probe "
            "(id bigint, quote_id bigint, status varchar(16))"
        )
    )
    for i, (quote_id, status) in enumerate(rows, start=1):
        await db.execute(
            text(
                "INSERT INTO dup_probe (id, quote_id, status) "
                "VALUES (:i, :q, :s)"
            ),
            {"i": i, "q": quote_id, "s": status},
        )
    return (
        await db.execute(
            text(
                f"""
                SELECT quote_id, count(*) AS n
                  FROM dup_probe
                 WHERE {predicate}
                 GROUP BY quote_id
                HAVING count(*) > 1
                 ORDER BY quote_id
                """
            )
        )
    ).fetchall()


async def test_the_migration_guard_can_go_red(db):
    """⚠️ A GUARD WITH NO FAILING CASE IS NOT A GUARD. 0030 refuses to run on a
    database that already holds duplicates rather than letting Postgres emit an
    opaque error naming one arbitrary pair. This builds that exact state and
    proves the detection query sees it."""
    found = await _probe(db, [(7, "sent"), (7, "draft"), (7, "void")])

    assert len(found) == 1, "the migration guard would have let this through"
    assert found[0].quote_id == 7
    # The voided third row is excluded — 2, not 3.
    assert found[0].n == 2


async def test_the_migration_guard_stays_green_on_clean_data(db):
    """🔑 RECORD THE ZERO. Without this, a predicate that flagged EVERYTHING
    would pass the test above and abort every deploy — the failure mode of a
    check nobody has seen say "no"."""
    assert await _probe(db, [(1, "sent"), (2, "sent"), (3, "void")]) == []
    # One live invoice plus any number of voided ones is the normal state after
    # a reissue, and must not read as a duplicate.
    assert await _probe(db, [(1, "sent"), (1, "void"), (1, "void")]) == []
    # Manual invoices carry no quote at all.
    assert await _probe(db, [(None, "sent"), (None, "sent")]) == []
