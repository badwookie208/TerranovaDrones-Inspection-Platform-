"""At most one LIVE invoice per quote.

🔴 WHY. Nothing stopped `POST /api/v1/invoices/from-quote/{id}` from running
twice. A second call produced a second invoice — same org, same quote, same
total, both payable, and nothing on either one saying the other existed. The
customer is billed twice and the only way to notice is to read the list.

🔑 WHY PARTIAL, NOT ABSOLUTE. Voiding is the normal accounting way to cancel an
invoice; you do not delete it. After a void the quote has to stay re-invoiceable
— an absolute `UNIQUE (quote_id)` would let one misclick strand the quote
forever, forcing a hand-built replacement that carries no `quote_id` and so is
no longer linked to what the customer signed. Excluding voided rows blocks the
double-billing without creating that trapdoor.

⚠️ THIS MIGRATION REFUSES TO RUN ON A DATABASE THAT ALREADY HAS DUPLICATES.
`CREATE UNIQUE INDEX` would fail there anyway, with a Postgres error that names
one arbitrary conflicting pair and nothing else. Deciding which of two real
invoices a customer owes is an accounting question, not a schema question, so
this refuses first and prints every offending quote with its invoice numbers.
The `preDeployCommand` aborts the deploy on a non-zero exit and Render keeps the
previous instance serving, so the failure mode is "deploy blocked, prod
untouched" — the right one.

To resolve, void the surplus invoice(s) — `PATCH /api/v1/invoices/{id}`
`{"status": "void"}` — which is also what should have happened at the time, then
re-run. Voided rows are outside the index.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None

INDEX_NAME = "uq_invoices_quote_id_live"

#: Must match `Invoice.__table_args__` in app/db/models.py exactly, or the
#: migration-drift guard (scripts/check_migration_drift.py) fails CI.
PREDICATE = "quote_id IS NOT NULL AND status <> 'void'"


def upgrade() -> None:
    conn = op.get_bind()

    duplicates = conn.execute(
        sa.text(
            f"""
            SELECT quote_id,
                   count(*)                       AS n,
                   array_agg(id ORDER BY id)      AS invoice_ids
              FROM invoices
             WHERE {PREDICATE}
             GROUP BY quote_id
            HAVING count(*) > 1
             ORDER BY quote_id
            """
        )
    ).fetchall()

    if duplicates:
        lines = [
            f"  quote {row.quote_id}: {row.n} live invoices — "
            + ", ".join(f"INV-{i:05d} (id {i})" for i in row.invoice_ids)
            for row in duplicates
        ]
        raise RuntimeError(
            "Refusing to add the one-live-invoice-per-quote index: "
            f"{len(duplicates)} quote(s) already carry more than one live "
            "invoice. Each is a customer billed twice. Void the surplus "
            'invoice(s) (PATCH /api/v1/invoices/{id} {"status": "void"}) and '
            "re-run; voided invoices are outside the index.\n"
            + "\n".join(lines)
        )

    op.create_index(
        INDEX_NAME,
        "invoices",
        ["quote_id"],
        unique=True,
        postgresql_where=sa.text(PREDICATE),
    )


def downgrade() -> None:
    op.drop_index(INDEX_NAME, table_name="invoices")
