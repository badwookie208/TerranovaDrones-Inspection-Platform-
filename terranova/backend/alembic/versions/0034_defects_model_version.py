"""record what model produced each defect

Revision ID: 0034
Revises: 0033
Create Date: 2026-09-08

🔴 THE INGEST RECEIVERS READ `model_version` AND THREW IT AWAY.

`batch_ingest_detection_findings` takes each finding's `model_version`, runs it
through `_is_publishable_model_version` to decide whether the batch may be
stored, and then never passes it to the `Defect(...)` constructor. The column
did not exist.

So for every finding already in the database — every census finding ever
ingested — the question *"which model produced this?"* has no answer. The gate
that admitted it was enforced and then forgotten.

⚠️ NULL ON EVERY PRE-EXISTING ROW, DELIBERATELY. There is nothing to backfill
from: the value was never stored anywhere. A server default would invent
provenance for findings whose provenance is genuinely unknown, and a reader
could not tell an invented one from a recorded one — which is the failure this
column exists to end.

Additive and non-destructive. Nothing reads the column yet, so the downgrade
loses nothing.
"""
from alembic import op
import sqlalchemy as sa

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "defects",
        sa.Column("model_version", sa.String(length=128), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("defects", "model_version")
