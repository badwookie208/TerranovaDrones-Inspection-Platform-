"""add users.last_seen_at

Revision ID: 0003
Revises: 0002
Create Date: 2026-05-28

"""
from alembic import op
import sqlalchemy as sa


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("idx_users_last_seen", "users", ["last_seen_at"])


def downgrade() -> None:
    op.drop_index("idx_users_last_seen", table_name="users")
    op.drop_column("users", "last_seen_at")
