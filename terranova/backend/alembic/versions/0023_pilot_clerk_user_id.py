"""pilots.clerk_user_id — pilot self-service portal auth link (Move #4 PR δ.1)

Revision ID: 0023
Revises: 0022
Create Date: 2026-07-10

Adds `pilots.clerk_user_id` — the Clerk subject a pilot authenticates as when
they log into the self-service portal (`get_current_pilot`, auth Model A). A
pilot is platform-scoped (no org), so they can't reuse the org-bound
`get_current_user`; instead they get their own Clerk identity linked here.

Nullable + UNIQUE: a pilot row can exist before its Clerk account is provisioned
(the founder seeds pilots by email first, then links a login), and Postgres
treats NULLs as distinct so many unlinked pilots coexist. The unique constraint
guarantees one pilot per Clerk identity once linked.

See docs/scoping/competitive-managed-services-tier-2026-06-28.md (PR δ).
"""
from alembic import op
import sqlalchemy as sa


revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "pilots",
        sa.Column("clerk_user_id", sa.String(length=255), nullable=True),
    )
    op.create_unique_constraint("uq_pilots_clerk_user_id", "pilots", ["clerk_user_id"])


def downgrade() -> None:
    op.drop_constraint("uq_pilots_clerk_user_id", "pilots", type_="unique")
    op.drop_column("pilots", "clerk_user_id")
