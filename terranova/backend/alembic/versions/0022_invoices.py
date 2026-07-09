"""invoices + invoice_line_items — customer invoicing (org-hierarchy PR 7)

Revision ID: 0022
Revises: 0021
Create Date: 2026-07-09

Org-scoped invoices (Q5: at the sub-org level; a parent sees children's via
accessible_org_ids), optionally generated from an accepted quote. Manual
paid/unpaid status — no payment processor in v1.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "invoices",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "quote_id",
            sa.BigInteger(),
            sa.ForeignKey("quotes.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="draft"),
        sa.Column("amount_total_usd", sa.Numeric(12, 2), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("idx_invoices_org", "invoices", ["organization_id"])
    op.create_table(
        "invoice_line_items",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "invoice_id",
            sa.BigInteger(),
            sa.ForeignKey("invoices.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=256), nullable=False),
        sa.Column("amount_usd", sa.Numeric(12, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "idx_invoice_line_items_invoice_position",
        "invoice_line_items",
        ["invoice_id", "position"],
    )


def downgrade() -> None:
    op.drop_index(
        "idx_invoice_line_items_invoice_position", table_name="invoice_line_items"
    )
    op.drop_table("invoice_line_items")
    op.drop_index("idx_invoices_org", table_name="invoices")
    op.drop_table("invoices")
