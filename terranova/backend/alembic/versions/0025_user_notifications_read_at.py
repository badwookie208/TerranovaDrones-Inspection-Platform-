"""users.notifications_read_at — in-app notifications read watermark

Revision ID: 0025
Revises: 0024
Create Date: 2026-07-12

Adds a nullable timestamp watermark for the customer notifications feed
(app/services/notification_service.py). The feed is DERIVED — there is no
`notifications` table; items are computed on read from inspections / critical
defects / reports. "Unread" is a single per-user watermark: an item is unread
when its event timestamp is newer than notifications_read_at. NULL (the backfill
value for every existing user) means the feed was never opened, so all items
count as unread until the user first marks the feed read.

See docs/scoping/customer-notifications-hub-2026-07-12.md.
"""
from alembic import op
import sqlalchemy as sa


revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "notifications_read_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "notifications_read_at")
