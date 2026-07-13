"""users.is_active — soft deactivation for customer team management

Revision ID: 0027
Revises: 0026
Create Date: 2026-07-12

Adds a boolean active flag (default true) so a customer org admin can
deactivate a teammate without a hard delete. `get_current_user` rejects an
inactive user (403), blocking their sign-in while preserving their history and
allowing reactivation. server_default true backfills every existing user as
active. See docs/scoping/team-management-2026-07-12.md.
"""
from alembic import op
import sqlalchemy as sa


revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "is_active")
