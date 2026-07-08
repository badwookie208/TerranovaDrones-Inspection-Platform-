"""Pilots directory for the managed-flight marketplace (Move #4 PR α.1)

Revision ID: 0016
Revises: 0015
Create Date: 2026-07-08

Adds a PLATFORM-scoped `pilots` table (no organization_id): curated
independent Part 107 pilots matched to a customer's site by service radius.
Categoricals are String, not pg enums (0012 precedent). home_location is a
PostGIS POINT with a GiST index for the ST_DistanceSphere availability query.
See docs/scoping/competitive-managed-services-tier-2026-06-28.md.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from geoalchemy2 import Geometry


revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pilots",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column(
            "credential_level",
            sa.String(length=32),
            nullable=False,
            server_default="part107_ir_insured",
        ),
        sa.Column(
            "certifications",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "home_location",
            Geometry("POINT", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column(
            "service_radius_km", sa.Float(), nullable=False, server_default="160"
        ),
        sa.Column(
            "accepts_substation",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("pilot_fee_usd", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column(
            "platform_markup_pct",
            sa.Numeric(precision=5, scale=2),
            nullable=True,
            server_default="20",
        ),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="active"
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("email", name="uq_pilots_email"),
    )
    op.create_index("idx_pilots_status", "pilots", ["status"])
    op.create_index(
        "idx_pilots_home_location",
        "pilots",
        ["home_location"],
        postgresql_using="gist",
    )


def downgrade() -> None:
    op.drop_index("idx_pilots_home_location", table_name="pilots")
    op.drop_index("idx_pilots_status", table_name="pilots")
    op.drop_table("pilots")
