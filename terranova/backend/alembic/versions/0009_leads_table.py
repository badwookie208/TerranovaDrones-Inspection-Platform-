"""leads intake table for the free-first-flight funnel (Move #2 PR β)

Revision ID: 0009
Revises: 0008
Create Date: 2026-06-29

Public POST `/api/v1/leads/free-flight-request` writes here. Admin
GET `/api/v1/leads` reads here. The table self-documents who/when/what
so it doubles as the audit trail (audit_log requires NOT NULL
organization_id and leads have no org context yet — they're
pre-customer).

`status` + `source` are VARCHAR + check-constrained at the
application layer, not PG enums. Matches the audit_log.action
precedent and avoids the multi-step ALTER TYPE dance when we add new
statuses (e.g. 'converted_to_customer') later.

`reviewed_by` → users.id, ON DELETE SET NULL (mirrors
audit_log.user_id) so we don't lose the lead history when a reviewer
account is deleted.
"""
from alembic import op
import sqlalchemy as sa


revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "leads",
        sa.Column(
            "id",
            sa.BigInteger,
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("email", sa.String(256), nullable=False),
        sa.Column("vertical", sa.String(32), nullable=False),
        sa.Column("capacity_mw", sa.Float, nullable=True),
        sa.Column("location", sa.String(256), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default="new",
        ),
        sa.Column(
            "source",
            sa.String(64),
            nullable=False,
            server_default="pricing_page",
        ),
        sa.Column(
            "reviewed_by",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "reviewed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("reviewer_note", sa.Text, nullable=True),
    )
    op.create_index("idx_leads_created_at", "leads", ["created_at"])
    op.create_index("idx_leads_email", "leads", ["email"])
    op.create_index("idx_leads_status", "leads", ["status"])


def downgrade() -> None:
    op.drop_index("idx_leads_status", table_name="leads")
    op.drop_index("idx_leads_email", table_name="leads")
    op.drop_index("idx_leads_created_at", table_name="leads")
    op.drop_table("leads")
