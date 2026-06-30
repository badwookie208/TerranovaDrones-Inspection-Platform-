"""quotes + quote_line_items tables for the sales-team-on-site quote workflow (Quote system arc PR β.1)

Revision ID: 0010
Revises: 0009
Create Date: 2026-06-30

Sales rep enters vertical-specific site data on a tablet → backend
auto-computes tier_base from the locked formula (D9 solar / D10
substation) → rep adds editable line items (special payload surcharge,
NERC CIP, travel premium, multi-year discount, etc.) → optional
manual override of the final total.

Status + vertical are VARCHAR not PG enum — matches the leads
precedent (#235) so we can add new statuses (e.g. 'archived',
'superseded') without the multi-step ALTER TYPE dance.

`created_by` → users.id ON DELETE SET NULL so we don't lose quote
history when a sales-rep account is deleted (mirrors
leads.reviewed_by + audit_log.user_id).

`pdf_s3_key` is nullable here because PR β.1 ships without PDF
render. PR β.2 will populate it after WeasyPrint output uploads to S3.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quotes",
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
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("customer_name", sa.String(256), nullable=False),
        sa.Column("customer_email", sa.String(256), nullable=False),
        sa.Column("customer_company", sa.String(256), nullable=True),
        sa.Column("customer_location", sa.String(256), nullable=False),
        sa.Column("vertical", sa.String(32), nullable=False),
        sa.Column(
            "inputs",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "tier_base_amount_usd",
            sa.Numeric(12, 2),
            nullable=False,
        ),
        sa.Column(
            "total_amount_usd",
            sa.Numeric(12, 2),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default="draft",
        ),
        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column("pdf_s3_key", sa.Text, nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
    )
    op.create_index("idx_quotes_status_created", "quotes", ["status", sa.text("created_at DESC")])
    op.create_index("idx_quotes_customer_email", "quotes", ["customer_email"])
    op.create_index("idx_quotes_expires_at", "quotes", ["expires_at"])

    op.create_table(
        "quote_line_items",
        sa.Column(
            "id",
            sa.BigInteger,
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column(
            "quote_id",
            sa.BigInteger,
            sa.ForeignKey("quotes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("label", sa.String(256), nullable=False),
        sa.Column("amount_usd", sa.Numeric(12, 2), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("idx_quote_line_items_quote_position", "quote_line_items", ["quote_id", "position"])


def downgrade() -> None:
    op.drop_index("idx_quote_line_items_quote_position", table_name="quote_line_items")
    op.drop_table("quote_line_items")
    op.drop_index("idx_quotes_expires_at", table_name="quotes")
    op.drop_index("idx_quotes_customer_email", table_name="quotes")
    op.drop_index("idx_quotes_status_created", table_name="quotes")
    op.drop_table("quotes")
