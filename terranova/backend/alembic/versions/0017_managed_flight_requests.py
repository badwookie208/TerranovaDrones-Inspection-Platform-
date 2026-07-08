"""Managed-flight dispatch requests (Move #4 PR α.2)

Revision ID: 0017
Revises: 0016
Create Date: 2026-07-08

Adds the org-scoped `managed_flight_requests` table: a customer's request for a
platform pilot to fly a given inspection. FK to the platform-scoped pilots
table (RESTRICT — an active pilot with live requests can't be hard-deleted).
See docs/scoping/competitive-managed-services-tier-2026-06-28.md.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "managed_flight_requests",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "inspection_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inspections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "pilot_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("pilots.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "requested_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="requested"
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "idx_managed_flight_requests_org", "managed_flight_requests", ["organization_id"]
    )
    op.create_index(
        "idx_managed_flight_requests_inspection",
        "managed_flight_requests",
        ["inspection_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "idx_managed_flight_requests_inspection", table_name="managed_flight_requests"
    )
    op.drop_index(
        "idx_managed_flight_requests_org", table_name="managed_flight_requests"
    )
    op.drop_table("managed_flight_requests")
