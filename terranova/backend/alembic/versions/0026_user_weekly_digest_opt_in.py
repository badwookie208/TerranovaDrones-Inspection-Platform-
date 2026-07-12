"""users.weekly_digest_opt_in — per-user weekly digest email opt-out

Revision ID: 0026
Revises: 0025
Create Date: 2026-07-12

Adds a boolean opt-in flag (default true) for the weekly digest email
(app/services/weekly_digest.py). server_default true backfills every existing
user as opted-in, preserving current behavior. The digest still only targets
org ADMINs; an admin who opts out is skipped in the send loop.

See docs/scoping/customer-notifications-hub-2026-07-12.md.
"""
from alembic import op
import sqlalchemy as sa


revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "weekly_digest_opt_in",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "weekly_digest_opt_in")
