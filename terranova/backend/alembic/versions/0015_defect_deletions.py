"""defect_deletions tombstones for mobile sync (Phase 0 P0.2 follow-up, D-b)

Revision ID: 0015
Revises: 0014
Create Date: 2026-07-02

Records deleted defects so the mobile offline client can prune them on sync
(field_sync_service returns them as `deleted_ids`). See
docs/scoping/mobile-app-phase0-access-sync-2026-07-02.md.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "defect_deletions",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False
        ),
        sa.Column("defect_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "site_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sites.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "idx_defect_deletions_site_time",
        "defect_deletions",
        ["site_id", "deleted_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "idx_defect_deletions_site_time", table_name="defect_deletions"
    )
    op.drop_table("defect_deletions")
