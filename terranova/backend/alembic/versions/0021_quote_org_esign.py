"""quotes: organization_id + e-sign fields — customer portal quote view/accept

Revision ID: 0021
Revises: 0020
Create Date: 2026-07-09

Adds organization_id (nullable; staff attaches a quote to a customer org so
the customer can view + accept it in the portal) plus the typed-signature
acceptance fields (accepted_at, accepted_by, signature_name). All nullable —
existing quotes are unattached + unaccepted, unchanged. ON DELETE SET NULL so
deleting an org/user doesn't cascade-delete quote history.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "quotes",
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "organizations.id",
                ondelete="SET NULL",
                name="fk_quotes_organization_id",
            ),
            nullable=True,
        ),
    )
    op.add_column(
        "quotes",
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "quotes",
        sa.Column(
            "accepted_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_quotes_accepted_by"),
            nullable=True,
        ),
    )
    op.add_column(
        "quotes",
        sa.Column("signature_name", sa.String(length=256), nullable=True),
    )
    op.create_index("idx_quotes_organization", "quotes", ["organization_id"])


def downgrade() -> None:
    op.drop_index("idx_quotes_organization", table_name="quotes")
    op.drop_column("quotes", "signature_name")
    op.drop_column("quotes", "accepted_by")
    op.drop_column("quotes", "accepted_at")
    op.drop_column("quotes", "organization_id")
