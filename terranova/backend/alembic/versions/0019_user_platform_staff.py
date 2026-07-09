"""users.is_platform_staff — Terranova cross-org staff role

Revision ID: 0019
Revises: 0018
Create Date: 2026-07-09

Adds is_platform_staff (default False) — a dimension orthogonal to the
per-org `role`. Staff are Terranova team members who read across ALL
customer orgs (the accessible_org_ids bypass) and operate the cross-org
sales endpoints (quotes / leads), which move from require_role('admin')
to require_staff in the same change so a customer-org admin can no longer
reach another tenant's quotes / leads.

server_default false backfills every existing user as non-staff; seed the
founder via scripts/seed_platform_staff.py after deploy.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from alembic import op
import sqlalchemy as sa


revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "is_platform_staff",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "is_platform_staff")
