"""Contractors (EPC) table + sites.contractor_id (EPC punch-list arc β.1)

Revision ID: 0013
Revises: 0012
Create Date: 2026-07-02

Adds an org-scoped Contractor entity (the EPC/installer that built a site) and
a nullable contractor_id FK on sites. Addressee of the post-commissioning
punch-list. See docs/scoping/epc-punch-list-arc-2026-07-02.md.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "contractors",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("contact_name", sa.String(length=255), nullable=True),
        sa.Column("contact_email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=64), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_contractors_org", "contractors", ["organization_id"])

    op.add_column(
        "sites",
        sa.Column(
            "contractor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("contractors.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("sites", "contractor_id")
    op.drop_index("idx_contractors_org", table_name="contractors")
    op.drop_table("contractors")
