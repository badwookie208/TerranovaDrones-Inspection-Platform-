"""users.clerk_user_id nullable — pending users for in-app onboarding

Revision ID: 0024
Revises: 0023
Create Date: 2026-07-11

In-app customer onboarding (docs/scoping/customer-onboarding-2026-07-11.md PR 3)
seeds a customer's primary user BEFORE they've signed in: the founder creates
the org + a "pending" user (by email) and sends a Clerk invitation. The user's
Clerk identity is unknown until they accept and sign in for the first time, at
which point the `user.created` webhook links `clerk_user_id` by verified-email
match (upsert_user_from_clerk).

So `users.clerk_user_id` becomes NULLABLE (was NOT NULL). The UNIQUE constraint
stays — Postgres treats NULLs as distinct, so many unlinked pending users
coexist, and once linked each Clerk identity maps to exactly one user. Mirrors
the pilots.clerk_user_id precedent (migration 0023).
"""
import sqlalchemy as sa

from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "users",
        "clerk_user_id",
        existing_type=sa.String(length=255),
        nullable=True,
    )


def downgrade() -> None:
    # NOTE: will fail if any pending (unlinked) users exist — that's correct;
    # they must be linked or removed before reinstating NOT NULL.
    op.alter_column(
        "users",
        "clerk_user_id",
        existing_type=sa.String(length=255),
        nullable=False,
    )
