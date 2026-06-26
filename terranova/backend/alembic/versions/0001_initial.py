"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-05-27

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from geoalchemy2 import Geometry

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Idempotent-recovery prologue: drop anything we're about to create
    # IF it already exists. Handles half-state from a previous failed
    # deploy attempt where the migration partially committed (e.g.
    # CREATE TYPE userrole succeeded but a later step failed).
    #
    # CRITICAL: wrapped in `autocommit_block()` so each DROP commits
    # before the rest of the migration runs. Without this, the DROPs
    # would be inside alembic's outer transaction — if any later step
    # in upgrade() fails, the DROPs get rolled back too, restoring the
    # orphan type and trapping every subsequent deploy attempt in the
    # same failure loop. autocommit_block ends alembic's transaction,
    # runs the prologue with autocommit on, and starts a fresh
    # transaction for the rest. Discovered during first prod deploy
    # (#199 didn't actually fix the loop because the DROPs were inside
    # the transaction; this PR commits them independently).
    #
    # On a clean first-time deploy every IF EXISTS is a no-op so the
    # only side effect is one extra round-trip; safe to keep
    # permanently. Tables dropped CASCADE so any FK or column
    # referencing the to-be-dropped enums goes with them.
    with op.get_context().autocommit_block():
        op.execute("DROP TABLE IF EXISTS reports CASCADE")
        op.execute("DROP TABLE IF EXISTS defects CASCADE")
        op.execute("DROP TABLE IF EXISTS defect_types CASCADE")
        op.execute("DROP TABLE IF EXISTS inspections CASCADE")
        op.execute("DROP TABLE IF EXISTS assets CASCADE")
        op.execute("DROP TABLE IF EXISTS sites CASCADE")
        op.execute("DROP TABLE IF EXISTS users CASCADE")
        op.execute("DROP TABLE IF EXISTS organizations CASCADE")
        op.execute("DROP TYPE IF EXISTS defectstatus")
        op.execute("DROP TYPE IF EXISTS inspectionstatus")
        op.execute("DROP TYPE IF EXISTS userrole")
        op.execute("DROP TYPE IF EXISTS assettype")
        op.execute("DROP TYPE IF EXISTS verticaltype")

    # Enable PostGIS
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    # Enums. Use `postgresql.ENUM` directly (NOT `sa.Enum`) with
    # `create_type=False`: `sa.Enum`'s `create_type` flag does NOT
    # survive the dialect translation to `postgresql.ENUM` at table-
    # compile time — the migration explicitly calls `.create(...)`
    # below, but `op.create_table` ALSO emits CREATE TYPE for each
    # column-referenced enum because the dialect-translated copy is
    # built with the default create_type=True. Result: CREATE TYPE
    # runs twice → DuplicateObjectError → migration rolls back.
    #
    # `postgresql.ENUM` here keeps the create_type=False attribute
    # through compilation; the explicit `.create()` calls below are
    # the sole authority for type creation.
    vertical_enum = postgresql.ENUM(
        "solar", "substation", "oil_gas", "agriculture",
        name="verticaltype", create_type=False,
    )
    asset_type_enum = postgresql.ENUM(
        "inverter", "combiner", "string", "module", "tracker_row",
        "transformer", "switchgear", "bushing", "other",
        name="assettype", create_type=False,
    )
    user_role_enum = postgresql.ENUM(
        "admin", "analyst", "viewer", "field_tech",
        name="userrole", create_type=False,
    )
    inspection_status_enum = postgresql.ENUM(
        "draft", "processing", "processed", "reviewed", "delivered", "failed",
        name="inspectionstatus", create_type=False,
    )
    defect_status_enum = postgresql.ENUM(
        "new", "acknowledged", "work_ordered", "in_progress", "resolved", "dismissed",
        name="defectstatus", create_type=False,
    )

    vertical_enum.create(op.get_bind())
    asset_type_enum.create(op.get_bind())
    user_role_enum.create(op.get_bind())
    inspection_status_enum.create(op.get_bind())
    defect_status_enum.create(op.get_bind())

    # Organizations
    op.create_table(
        "organizations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("slug", sa.String(255), unique=True, nullable=False),
        sa.Column("logo_url", sa.String(1024)),
        sa.Column("settings", postgresql.JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )

    # Users
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("clerk_user_id", sa.String(255), unique=True, nullable=False),
        sa.Column("email", sa.String(255), unique=True, nullable=False),
        sa.Column("full_name", sa.String(255)),
        sa.Column("role", user_role_enum, nullable=False, server_default="viewer"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("idx_users_org", "users", ["organization_id"])

    # Sites
    op.create_table(
        "sites",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("vertical", vertical_enum, nullable=False, server_default="solar"),
        sa.Column("location_text", sa.String(512)),
        sa.Column("centroid", Geometry("POINT", srid=4326, spatial_index=False)),
        sa.Column("boundary", Geometry("POLYGON", srid=4326, spatial_index=False)),
        sa.Column("capacity_mw", sa.Float),
        sa.Column("commissioned_date", sa.DateTime),
        sa.Column("module_count", sa.Integer),
        sa.Column("module_wp", sa.Integer),
        sa.Column("settings", postgresql.JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("idx_sites_org", "sites", ["organization_id"])
    op.create_index("idx_sites_centroid", "sites", ["centroid"], postgresql_using="gist")
    op.create_index("idx_sites_boundary", "sites", ["boundary"], postgresql_using="gist")

    # Assets (hierarchical)
    op.create_table(
        "assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "site_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sites.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "parent_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("assets.id", ondelete="CASCADE"),
        ),
        sa.Column("external_id", sa.String(255)),
        sa.Column("asset_type", asset_type_enum, nullable=False),
        sa.Column("name", sa.String(255)),
        sa.Column("geometry", Geometry("GEOMETRY", srid=4326, spatial_index=False)),
        sa.Column("metadata", postgresql.JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("site_id", "external_id", name="uq_asset_external_per_site"),
    )
    op.create_index("idx_assets_site", "assets", ["site_id"])
    op.create_index("idx_assets_parent", "assets", ["parent_id"])
    op.create_index("idx_assets_external_id", "assets", ["site_id", "external_id"])
    op.create_index("idx_assets_geometry", "assets", ["geometry"], postgresql_using="gist")

    # DefectTypes (taxonomy)
    op.create_table(
        "defect_types",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("vertical", vertical_enum, nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("iec_reference", sa.String(64)),
        sa.Column("description", sa.Text),
        sa.Column("default_severity", sa.Integer, server_default="3"),
        sa.UniqueConstraint("vertical", "code", name="uq_defect_type_vertical_code"),
    )

    # Inspections
    op.create_table(
        "inspections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "site_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sites.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("inspection_date", sa.DateTime, nullable=False),
        sa.Column("status", inspection_status_enum, nullable=False, server_default="draft"),
        sa.Column("pilot_name", sa.String(255)),
        sa.Column("drone_model", sa.String(255)),
        sa.Column("thermal_sensor", sa.String(255)),
        sa.Column("rgb_sensor", sa.String(255)),
        sa.Column("flight_altitude_m", sa.Float),
        sa.Column("gsd_cm", sa.Float),
        sa.Column("ambient_temp_c", sa.Float),
        sa.Column("irradiance_w_m2", sa.Float),
        sa.Column("wind_speed_ms", sa.Float),
        sa.Column("sky_conditions", sa.String(255)),
        sa.Column("capture_start", sa.DateTime),
        sa.Column("capture_end", sa.DateTime),
        sa.Column("orthomosaic_thermal_url", sa.String(1024)),
        sa.Column("orthomosaic_rgb_url", sa.String(1024)),
        sa.Column("raw_imagery_url", sa.String(1024)),
        sa.Column("processing_log", postgresql.JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("idx_inspections_site_date", "inspections", ["site_id", "inspection_date"])
    op.create_index("idx_inspections_status", "inspections", ["status"])

    # Defects
    op.create_table(
        "defects",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "inspection_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inspections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "asset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("assets.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "defect_type_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("defect_types.id"),
            nullable=False,
        ),
        sa.Column("severity", sa.Integer, nullable=False),
        sa.Column("status", defect_status_enum, nullable=False, server_default="new"),
        sa.Column("location", Geometry("POINT", srid=4326, spatial_index=False)),
        sa.Column("delta_temp_c", sa.Float),
        sa.Column("affected_module_count", sa.Integer, server_default="1"),
        sa.Column("thermal_image_url", sa.String(1024)),
        sa.Column("rgb_image_url", sa.String(1024)),
        sa.Column("estimated_power_loss_kw", sa.Float),
        sa.Column("estimated_annual_loss_usd", sa.Float),
        sa.Column("confidence", sa.Float),
        sa.Column("recommended_action", sa.Text),
        sa.Column("correlation_notes", postgresql.JSONB, server_default="[]"),
        sa.Column("notes", sa.Text),
        sa.Column("acknowledged_at", sa.DateTime),
        sa.Column(
            "acknowledged_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
        ),
        sa.Column("resolved_at", sa.DateTime),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("idx_defects_inspection", "defects", ["inspection_id"])
    op.create_index("idx_defects_asset", "defects", ["asset_id"])
    op.create_index("idx_defects_severity", "defects", ["severity"])
    op.create_index("idx_defects_status", "defects", ["status"])
    op.create_index("idx_defects_location", "defects", ["location"], postgresql_using="gist")

    # InverterReadings (time-series) — BigInteger PK for headroom past 2.1B rows
    op.create_table(
        "inverter_readings",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column(
            "asset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("assets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("timestamp", sa.DateTime, nullable=False),
        sa.Column("kw_output", sa.Float, nullable=False),
        sa.Column("expected_kw", sa.Float),
        sa.Column("irradiance_w_m2", sa.Float),
        sa.Column("ambient_temp_c", sa.Float),
        sa.Column("source", sa.String(64)),
    )
    op.create_index("idx_readings_asset_time", "inverter_readings", ["asset_id", "timestamp"])

    # Reports
    op.create_table(
        "reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "inspection_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inspections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("pdf_url", sa.String(1024), nullable=False),
        sa.Column(
            "generated_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
        ),
        sa.Column("template_version", sa.String(32)),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("idx_reports_inspection", "reports", ["inspection_id"])

    # Feedback
    op.create_table(
        "feedback_submissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id"),
        ),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("context", postgresql.JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("feedback_submissions")
    op.drop_table("reports")
    op.drop_table("inverter_readings")
    op.drop_table("defects")
    op.drop_table("inspections")
    op.drop_table("defect_types")
    op.drop_table("assets")
    op.drop_table("sites")
    op.drop_table("users")
    op.drop_table("organizations")
    op.execute("DROP TYPE IF EXISTS defectstatus")
    op.execute("DROP TYPE IF EXISTS inspectionstatus")
    op.execute("DROP TYPE IF EXISTS userrole")
    op.execute("DROP TYPE IF EXISTS assettype")
    op.execute("DROP TYPE IF EXISTS verticaltype")
