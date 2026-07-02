"""user_site_assignments — per-site access for field_tech (mobile Phase 0 P0.1)

Revision ID: 0014
Revises: 0013
Create Date: 2026-07-02

Per-site access model for the technician mobile app: a field_tech user sees only
the sites they're assigned to (other roles stay org-wide). See
docs/scoping/mobile-app-phase0-access-sync-2026-07-02.md.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_site_assignments",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "site_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sites.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "site_id", name="uq_user_site_assignment"),
    )
    op.create_index(
        "idx_user_site_assignment_user", "user_site_assignments", ["user_id"]
    )
    op.create_index(
        "idx_user_site_assignment_site", "user_site_assignments", ["site_id"]
    )


def downgrade() -> None:
    op.drop_index("idx_user_site_assignment_site", table_name="user_site_assignments")
    op.drop_index("idx_user_site_assignment_user", table_name="user_site_assignments")
    op.drop_table("user_site_assignments")
