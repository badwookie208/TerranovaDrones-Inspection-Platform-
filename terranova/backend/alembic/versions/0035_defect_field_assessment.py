"""a field technician's assessment of a finding, and the office's review of it

Revision ID: 0035
Revises: 0034
Create Date: 2026-09-15

🔴 A FINDING COULD BE LABELLED "NOT REAL" BY ONE ROLE, AND THE ROW COULD NOT
SAY WHO OR WHY. `field_tech` was allowed to PATCH `status=dismissed` directly
(#847 admitted it so a false positive would not be laundered into `resolved`),
and the only record was an audit row reading `update` / `{}` (fixed in #861).
No shipped field UI ever exercised the permission, but the permission was the
whole design: a single unsupervised tap was the platform's one path to "not a
defect".

The owner's decision (2026-09-15): **field proposes, office confirms.** The
technician records an ASSESSMENT — not a defect / a duplicate / needs another
visit — with a reason; an office role CONFIRMS it (which is what moves the
status) or REJECTS it. The proposal and the review are both stamped on the row.

⚠️ NULL ON EVERY PRE-EXISTING ROW, DELIBERATELY. No assessment was ever
recorded, so there is nothing to backfill from; a default would invent a field
opinion for findings nobody has stood in front of.

⛔ THE DOWNGRADE IS NOT A CLEAN UNDO. It drops every recorded assessment, who
made it, when, why, and how the office answered — human judgement that exists
nowhere else. A CODE rollback does NOT need it: the migration is purely
additive and older code ignores the columns, so leave 0035 applied and roll the
image back instead.

🔑 Both enums carry their FULL value set now. `ALTER TYPE ... ADD VALUE` later
cannot USE the new value inside the migration that adds it (PostgreSQL: "unsafe
use of new value of enum type"), and enum values can never be removed (see
0005's downgrade). Up front is free; later is not.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None

#: Must match `FieldAssessment` / `FieldAssessmentReview` in app/db/models.py —
#: the drift guard DOES compare the columns' enum types.
_ASSESSMENT_VALUES = ("not_a_defect", "duplicate", "needs_revisit")
_REVIEW_VALUES = ("confirmed", "rejected")

INDEX_NAME = "idx_defects_field_assessment_pending"
#: ⚠️ Must match `Defect.__table_args__` in app/db/models.py — by HAND. Alembic's
#: autogenerate does not compare partial-index predicates (measured
#: 2026-09-15: `uq_invoices_quote_id_live`'s model text differs from its stored
#: predicate and the guard is green), so the drift guard cannot catch a
#: mismatch here.
PREDICATE = "field_assessment IS NOT NULL AND field_assessment_review IS NULL"


def upgrade() -> None:
    bind = op.get_bind()

    # Created explicitly, referenced with create_type=False below, so each type
    # is created exactly once (0001 records why a second implicit CREATE TYPE
    # is a DuplicateObjectError).
    sa.Enum(*_ASSESSMENT_VALUES, name="fieldassessment").create(bind)
    sa.Enum(*_REVIEW_VALUES, name="fieldassessmentreview").create(bind)

    op.add_column(
        "defects",
        sa.Column(
            "field_assessment",
            sa.Enum(*_ASSESSMENT_VALUES, name="fieldassessment", create_type=False),
            nullable=True,
        ),
    )
    # FKs inline on the column: it is new and all-NULL, so PostgreSQL has
    # nothing to validate. A separate ADD CONSTRAINT would scan the table.
    op.add_column(
        "defects",
        sa.Column(
            "field_assessment_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "defects",
        sa.Column("field_assessment_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "defects",
        sa.Column("field_assessment_reason", sa.Text(), nullable=True),
    )
    op.add_column(
        "defects",
        sa.Column(
            "field_assessment_review",
            sa.Enum(*_REVIEW_VALUES, name="fieldassessmentreview", create_type=False),
            nullable=True,
        ),
    )
    op.add_column(
        "defects",
        sa.Column(
            "field_assessment_reviewed_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "defects",
        sa.Column(
            "field_assessment_reviewed_at", sa.DateTime(timezone=True), nullable=True
        ),
    )
    op.add_column(
        "defects",
        sa.Column(
            "dismissed_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "defects",
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
    )

    # The office queue: proposals nobody has reviewed. Partial, so it stays
    # proportional to the assessed set rather than to `defects`. Plain CREATE
    # INDEX (CONCURRENTLY cannot run inside alembic's transaction); at the
    # current table size the SHARE lock is milliseconds.
    op.create_index(
        INDEX_NAME,
        "defects",
        ["inspection_id"],
        postgresql_where=sa.text(PREDICATE),
    )


def downgrade() -> None:
    # ⛔ Destroys every recorded assessment and review — see the module docstring.
    op.drop_index(INDEX_NAME, table_name="defects")
    for column in (
        "dismissed_at",
        "dismissed_by",
        "field_assessment_reviewed_at",
        "field_assessment_reviewed_by",
        "field_assessment_review",
        "field_assessment_reason",
        "field_assessment_at",
        "field_assessment_by",
        "field_assessment",
    ):
        op.drop_column("defects", column)
    # After the column drops: DROP TYPE fails while a column still uses it.
    op.execute("DROP TYPE IF EXISTS fieldassessmentreview")
    op.execute("DROP TYPE IF EXISTS fieldassessment")
