"""substation defect fields: nerc_cip_classification + source_detection_id

Revision ID: 0007
Revises: 0006
Create Date: 2026-06-24

G1.γ.1 of the substation SaaS surface arc. Adds two fields to
`defects`:

- `nerc_cip_classification` — mirrors operator-side per-defect
  classification (`SubstationDetection.nerc_cip_classification`).
  Reuses the `nerccipclassification` PG enum created in 0006. Null
  for solar defects + any defect the operator hasn't classified.
  Drives role-gated reads: viewers see only `public` or NULL;
  admins see everything.

- `source_detection_id` — UUID from operator-side
  `SubstationDetection.detection_id`. Enables idempotent batch
  ingestion via `UniqueConstraint(inspection_id, source_detection_id)`:
  re-running `tnv.delivery` against the same inspection doesn't dupe.

Both columns are nullable so existing solar defects keep working
unchanged (their source_detection_id stays NULL since solar
ingestion goes through a different path today).
"""
from alembic import op
import sqlalchemy as sa


revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # `nerccipclassification` PG enum type was created in 0006; reuse it.
    op.add_column(
        "defects",
        sa.Column(
            "nerc_cip_classification",
            sa.Enum(
                "BCSI", "CEII", "public", "unknown",
                name="nerccipclassification",
                create_type=False,
            ),
            nullable=True,
        ),
    )
    op.add_column(
        "defects",
        sa.Column(
            "source_detection_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.create_unique_constraint(
        "uq_defects_source_detection_per_inspection",
        "defects",
        ["inspection_id", "source_detection_id"],
    )
    op.create_index(
        "idx_defects_nerc_cip",
        "defects",
        ["nerc_cip_classification"],
        postgresql_where=sa.text("nerc_cip_classification IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("idx_defects_nerc_cip", table_name="defects")
    op.drop_constraint(
        "uq_defects_source_detection_per_inspection",
        "defects",
        type_="unique",
    )
    op.drop_column("defects", "source_detection_id")
    op.drop_column("defects", "nerc_cip_classification")
