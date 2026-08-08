"""align the schema with the models: naive TIMESTAMP -> timestamptz, and 8 NOT NULLs

Revision ID: 0029
Revises: 0028
Create Date: 2026-08-08

Closes the 34 differences #578's drift check found between `app/db/models.py`
and the migrations — 31 here, the other 3 being index declarations where the
DATABASE was right and the model was wrong (fixed in models.py, no DDL).

🔴 THIS IS NOT COSMETIC. It fixes at least three endpoints that 500 on the
production schema. Proven by making the test suite build its schema from the
migrations instead of `Base.metadata.create_all`: 8 tests fail, 7 of them with

    TypeError: can't compare offset-naive and offset-aware datetimes

  * `document_service.list_documents`   — the documents hub list (4 tests)
  * `notification_service`              — the read/unread watermark (2 tests)
  * `field_sync_service.build_sync`     — POST /field/sync, the tablet (1 test)

Every one is the same mechanism: a datetime read back NAIVE from a `TIMESTAMP`
column, compared against an aware one built in Python from
`datetime.now(timezone.utc)`. The models have always declared
`DateTime(timezone=True)`; the migrations created `TIMESTAMP WITHOUT TIME ZONE`.

🔑 WHY `SET LOCAL TimeZone = 'UTC'` IS THE LOAD-BEARING LINE HERE.

Converting `timestamp` to `timestamptz` interprets each existing naive value as
being in the SESSION time zone. Get that wrong and every stored timestamp
silently shifts by the offset — on audit logs and inspection dates. The app has
always written `datetime.now(timezone.utc)`, so the stored values ARE UTC;
pinning the session to UTC states that, and makes the result independent of
whatever `TimeZone` the deploying session happens to have.

It is also what keeps this cheap: since PostgreSQL 12 the conversion needs NO
TABLE REWRITE when the session TimeZone is UTC, because the on-disk
representation is already the same. With UTC set, this is a catalogue update on
`audit_log` and `defects` rather than a lock-and-rewrite. An explicit
`USING col AT TIME ZONE 'UTC'` would be equally correct and would FORCE the
rewrite, which is why it is not used.

⚠️ If you ever run this against a database whose stored naive values are NOT
UTC, this migration is wrong for that database. Nothing in this codebase has
ever written anything else.

The 8 NOT NULLs each have a server default already, so existing NULLs are
backfilled with that same default before the constraint is applied — otherwise
the ALTER fails at deploy time on any row that predates the default.
"""
from __future__ import annotations

from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


#: (table, column) — every column the models declare as DateTime(timezone=True)
#: that the migrations created as naive TIMESTAMP.
TIMESTAMP_COLUMNS: tuple[tuple[str, str], ...] = (
    ("assets", "created_at"),
    ("assets", "updated_at"),
    ("defects", "acknowledged_at"),
    ("defects", "created_at"),
    ("defects", "resolved_at"),
    ("defects", "updated_at"),
    ("feedback_submissions", "created_at"),
    ("feedback_submissions", "updated_at"),
    ("inspections", "capture_end"),
    ("inspections", "capture_start"),
    ("inspections", "created_at"),
    ("inspections", "inspection_date"),
    ("inspections", "updated_at"),
    ("inverter_readings", "timestamp"),
    ("organizations", "created_at"),
    ("organizations", "updated_at"),
    ("reports", "created_at"),
    ("reports", "updated_at"),
    ("sites", "commissioned_date"),
    ("sites", "created_at"),
    ("sites", "updated_at"),
    ("users", "created_at"),
    ("users", "updated_at"),
)

#: (table, column, server_default_sql) — models say NOT NULL, the database
#: allowed NULL. The default is the one already on the column, so the backfill
#: writes exactly what a fresh insert would have written.
NOT_NULL_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("assets", "metadata", "'{}'::jsonb"),
    ("defect_types", "default_severity", "3"),
    ("defects", "affected_module_count", "1"),
    ("defects", "correlation_notes", "'[]'::jsonb"),
    ("feedback_submissions", "context", "'{}'::jsonb"),
    ("inspections", "processing_log", "'{}'::jsonb"),
    ("organizations", "settings", "'{}'::jsonb"),
    ("sites", "settings", "'{}'::jsonb"),
)


def upgrade() -> None:
    # See the module docstring — this line is both the correctness guarantee
    # and the reason this does not rewrite audit_log.
    op.execute("SET LOCAL TimeZone = 'UTC'")

    for table, column in TIMESTAMP_COLUMNS:
        # Raw DDL rather than op.alter_column: alter_column re-emits nullability
        # and server defaults from whatever it is told, and getting one of those
        # wrong on 23 columns is a far larger risk than the type change itself.
        op.execute(
            f'ALTER TABLE {table} ALTER COLUMN "{column}" '
            f'TYPE timestamp with time zone'
        )

    for table, column, default_sql in NOT_NULL_COLUMNS:
        # Backfill first: SET NOT NULL fails outright on a single NULL row, and
        # failing here means failing inside Render's preDeployCommand.
        op.execute(
            f'UPDATE {table} SET "{column}" = {default_sql} '
            f'WHERE "{column}" IS NULL'
        )
        op.execute(f'ALTER TABLE {table} ALTER COLUMN "{column}" SET NOT NULL')


def downgrade() -> None:
    op.execute("SET LOCAL TimeZone = 'UTC'")

    for table, column, _default_sql in NOT_NULL_COLUMNS:
        op.execute(f'ALTER TABLE {table} ALTER COLUMN "{column}" DROP NOT NULL')

    for table, column in TIMESTAMP_COLUMNS:
        # Symmetric: with the session pinned to UTC this reads the tz-aware
        # value back out as its UTC wall time, which is what was there before.
        op.execute(
            f'ALTER TABLE {table} ALTER COLUMN "{column}" '
            f'TYPE timestamp without time zone'
        )
