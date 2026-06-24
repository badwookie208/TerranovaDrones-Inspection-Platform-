"""substation NERC CIP classification on sites

Revision ID: 0006
Revises: 0005
Create Date: 2026-06-24

G1.β of the substation SaaS surface arc.

Adds `nerc_cip_classification` as a first-class column on `sites`
with a new PG enum type matching the operator-side 4-value set
(BCSI / CEII / public / unknown). Per the scoping memo's decision,
the field is visible to all org users; defect-level role gating
lands in G1.γ.
"""
from alembic import op
import sqlalchemy as sa


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()

    # Create the NERC CIP enum type. Matches
    # ml.inference.substation.record.NercCipClassification literal set.
    nerc_cip_enum = sa.Enum(
        "BCSI", "CEII", "public", "unknown",
        name="nerccipclassification",
    )
    nerc_cip_enum.create(bind)

    # Add the column. Nullable for backward compatibility with existing
    # solar sites which don't carry a substation classification. The
    # service layer will refuse to update the field on non-substation
    # sites (per G1.β's enforcement contract).
    op.add_column(
        "sites",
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


def downgrade() -> None:
    op.drop_column("sites", "nerc_cip_classification")
    op.execute("DROP TYPE IF EXISTS nerccipclassification")
