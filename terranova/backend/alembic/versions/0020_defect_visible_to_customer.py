"""defects.visible_to_customer — customer-visibility gate

Revision ID: 0020
Revises: 0019
Create Date: 2026-07-09

Adds visible_to_customer (default True) so Terranova staff can unpublish a
specific defect from the customer's view (sensitive / draft / disputed).
Non-staff reads filter to visible_to_customer=True; staff see all.

server_default true backfills every existing defect as visible — nothing
disappears from a customer's dashboard on deploy (visible-by-default model,
owner decision 2026-07-09). A publish-first workflow can layer on later.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from alembic import op
import sqlalchemy as sa


revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "defects",
        sa.Column(
            "visible_to_customer",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )


def downgrade() -> None:
    op.drop_column("defects", "visible_to_customer")
