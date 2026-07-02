"""Add inspection_type to inspections (post-commissioning arc β.1)

Revision ID: 0012
Revises: 0011
Create Date: 2026-07-02

Adds inspection_type (routine | post_commissioning) so a newly-commissioned
site can get an acceptance inspection with a distinct report + acceptance
grading. VARCHAR not pg-enum (leads/quote precedent #235) — avoids the ALTER
TYPE dance when adding types later. server_default 'routine' backfills existing
rows and keeps every current flow unchanged.

See docs/scoping/post-commissioning-inspection-arc-2026-07-02.md.
"""
from alembic import op
import sqlalchemy as sa


revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "inspections",
        sa.Column(
            "inspection_type",
            sa.String(length=32),
            nullable=False,
            server_default="routine",
        ),
    )


def downgrade() -> None:
    op.drop_column("inspections", "inspection_type")
