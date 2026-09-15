"""
Terranova database models.

Conventions:
- UUIDs for all primary keys (except time-series tables)
- TimestampMixin on all entities that aren't append-only
- Multi-tenancy enforced by always scoping queries to organization_id
- PostGIS Geometry columns use SRID 4326 (WGS84)
- Asset hierarchy via parent_id self-reference

Do not modify this file without updating ARCHITECTURE.md and writing an
Alembic migration.
"""

from datetime import datetime, timezone
from enum import Enum
from uuid import UUID, uuid4

from decimal import Decimal

from sqlalchemy import (
    Column, String, Integer, BigInteger, Float, Boolean, DateTime, ForeignKey,
    Numeric, Text, Index, Enum as SAEnum, UniqueConstraint, text
)
from sqlalchemy.dialects.postgresql import UUID as PgUUID, JSONB
from sqlalchemy.orm import DeclarativeBase, relationship, Mapped, mapped_column
from geoalchemy2 import Geometry


def _pg_enum(enum_cls):
    """SAEnum bound to Python enum .value strings so create_all matches the Alembic migration (lowercase literals)."""
    return SAEnum(enum_cls, values_callable=lambda x: [e.value for e in x])



class Base(DeclarativeBase):
    pass


# ---- Enums ----

class VerticalType(str, Enum):
    SOLAR = "solar"
    SUBSTATION = "substation"
    OIL_GAS = "oil_gas"
    AGRICULTURE = "agriculture"


class AssetType(str, Enum):
    # Solar
    INVERTER = "inverter"
    COMBINER = "combiner"
    STRING = "string"
    MODULE = "module"
    TRACKER_ROW = "tracker_row"
    # Substation — hierarchy: SITE → BAY → equipment
    # The 9 equipment types mirror ml.inference.substation.record.ComponentClass
    # 1:1 (its "unknown" maps to AssetType.OTHER). Pin order is checked by
    # tests/test_substation_asset_type_parity.py.
    BAY = "bay"
    BUSHING = "bushing"
    CT_PT = "ct_pt"
    BREAKER = "breaker"
    DISCONNECT_SWITCH = "disconnect_switch"
    TRANSFORMER_RADIATOR = "transformer_radiator"
    TRANSFORMER_TANK = "transformer_tank"
    INSULATOR = "insulator"
    CONDUCTOR = "conductor"
    ARRESTER = "arrester"
    # Legacy substation values — kept for backward compatibility with any
    # rows written before the G1.α migration (0005) extended the enum.
    # New code should prefer TRANSFORMER_TANK / TRANSFORMER_RADIATOR /
    # the specific equipment types above. Cannot be removed without
    # recreating the PG enum type.
    TRANSFORMER = "transformer"
    SWITCHGEAR = "switchgear"
    # Generic
    OTHER = "other"


class UserRole(str, Enum):
    ADMIN = "admin"
    ANALYST = "analyst"
    VIEWER = "viewer"
    FIELD_TECH = "field_tech"


class NercCipClassification(str, Enum):
    """NERC CIP classification for substation sites.

    Mirrors `ml.inference.substation.record.NercCipClassification` 1:1.
    See `tests/test_substation_taxonomy.py` for the parity drift-guard.

    Values:
      - `BCSI`: BES Cyber System Information; blocks customer delivery
        by design (per IEEE 1247 + NERC CIP-011-3).
      - `CEII`: Critical Energy Infrastructure Information; same
        delivery block, FERC § 388.113.
      - `public`: public-facing bay; safe to publish.
      - `unknown`: operator hasn't classified yet (platform default;
        publishability gate forces an explicit decision per mission).
    """
    BCSI = "BCSI"
    CEII = "CEII"
    PUBLIC = "public"
    UNKNOWN = "unknown"


class InspectionStatus(str, Enum):
    DRAFT = "draft"
    PROCESSING = "processing"
    PROCESSED = "processed"
    REVIEWED = "reviewed"
    DELIVERED = "delivered"
    FAILED = "failed"


class InspectionType(str, Enum):
    """Routine outdoor thermography (IEC TS 62446-3) vs a post-commissioning
    acceptance inspection of a newly-built site (IEC 62446-1). Post-commissioning
    switches the report template + turns on acceptance grading; see
    docs/scoping/post-commissioning-inspection-arc-2026-07-02.md."""

    ROUTINE = "routine"
    POST_COMMISSIONING = "post_commissioning"


class DefectStatus(str, Enum):
    NEW = "new"
    ACKNOWLEDGED = "acknowledged"
    WORK_ORDERED = "work_ordered"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class FieldAssessment(str, Enum):
    """What a field technician, standing at the module, says about a finding.

    A PROPOSAL, never a status change: the office confirms or rejects it
    (`FieldAssessmentReview`). Named `assessment` on purpose — `verdict` is
    the inspector's adjudication term in the operator app, and `dismissed`
    already means "operator reviewed, known-good" in the customer PDF.

    🔑 The full value set is fixed here up front: a Postgres enum value added
    later cannot be USED in the migration that adds it, and can never be
    removed.
    """
    NOT_A_DEFECT = "not_a_defect"
    DUPLICATE = "duplicate"
    NEEDS_REVISIT = "needs_revisit"


class FieldAssessmentReview(str, Enum):
    """The office's second signature on a `FieldAssessment`."""
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


# ---- Mixin ----

def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


# ---- Core entities ----

class Organization(Base, TimestampMixin):
    __tablename__ = "organizations"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    logo_url: Mapped[str | None] = mapped_column(String(1024))
    # Customer org hierarchy (parent -> sub-org). NULL = top-level/standalone
    # org (e.g. Orsted); a set value points at the parent (e.g. Permian's
    # parent_org_id = Orsted). Enforced depth <= 2 on write (see
    # app/services/org_access.py). ON DELETE RESTRICT: a parent with sub-orgs
    # can't be deleted out from under them.
    parent_org_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=True,
    )
    # settings: kwh_price_usd, sun_hours_per_day, module_replacement_cost_usd,
    # truck_roll_cost_usd, etc. Org-level defaults; overridden by site.settings
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)

    users = relationship("User", back_populates="organization", cascade="all, delete-orphan")
    sites = relationship("Site", back_populates="organization", cascade="all, delete-orphan")
    # Self-referential hierarchy. No delete cascade — the FK is RESTRICT.
    parent = relationship(
        "Organization", remote_side=[id], back_populates="sub_orgs"
    )
    sub_orgs = relationship("Organization", back_populates="parent")

    __table_args__ = (
        Index("idx_organizations_parent", "parent_org_id"),
    )


class User(Base, TimestampMixin):
    __tablename__ = "users"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Nullable: a "pending" user (in-app onboarding) exists before their Clerk
    # account does — seeded by email, then linked on first verified sign-in by
    # upsert_user_from_clerk. UNIQUE still holds (NULLs are distinct in PG).
    clerk_user_id: Mapped[str | None] = mapped_column(
        String(255), unique=True, nullable=True
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(_pg_enum(UserRole), default=UserRole.VIEWER, nullable=False)
    # Refreshed by the auth middleware on each request, throttled to one
    # write per ~5 min per user. Feeds the weekly digest's logins-this-week.
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Terranova cross-org staff flag — orthogonal to `role`. True => reads
    # across ALL customer orgs (see app/services/org_access.py) + may reach
    # the cross-org quotes/leads endpoints. False for every customer user.
    is_platform_staff: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    # Soft-deactivation for customer team management. False => the user can't
    # sign in (get_current_user 403s) but their row + history are preserved and
    # they can be reactivated. Backfilled true for every existing user.
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
    # Watermark for the in-app notifications feed (app/services/
    # notification_service.py). A derived notification (completed inspection /
    # critical defect / new report) is "unread" when its event timestamp is
    # newer than this. NULL = the feed was never opened, so everything counts
    # as unread. Bumped to now() by POST /notifications/mark-read.
    notifications_read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Per-user opt-out for the weekly digest email (app/services/
    # weekly_digest.py). Default true (opted in) — the digest still only sends
    # to org ADMINs; an admin who opts out is skipped in the send loop while
    # the org's "has admins" check is unaffected.
    weekly_digest_opt_in: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )

    organization = relationship("Organization", back_populates="users")
    __table_args__ = (
        Index("idx_users_org", "organization_id"),
        Index("idx_users_last_seen", "last_seen_at"),
    )


class Contractor(Base, TimestampMixin):
    """EPC / installer / O&M contractor — an org-owned record, addressee of the
    post-commissioning punch-list. Org-scoped like Site; not yet a platform
    user. See docs/scoping/epc-punch-list-arc-2026-07-02.md."""
    __tablename__ = "contractors"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    contact_name: Mapped[str | None] = mapped_column(String(255))
    contact_email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(64))
    notes: Mapped[str | None] = mapped_column(Text)

    sites = relationship("Site", back_populates="contractor")

    __table_args__ = (
        Index("idx_contractors_org", "organization_id"),
    )


class Pilot(Base, TimestampMixin):
    """A curated independent Part 107 drone pilot in the managed-flight
    marketplace (competitive Move #4).

    PLATFORM-scoped, not org-scoped: pilots are shared across every customer
    org and matched to a site by service radius. Categoricals are stored as
    ``String`` (0012 precedent) rather than pg enums. See
    docs/scoping/competitive-managed-services-tier-2026-06-28.md.
    """
    __tablename__ = "pilots"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    # Clerk subject the pilot authenticates as in the self-service portal
    # (`get_current_pilot`, auth Model A — PR δ.1). Nullable + unique: a pilot
    # exists (seeded by email) before its login is provisioned; NULLs are
    # distinct in Postgres so many unlinked pilots coexist.
    clerk_user_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    # D2 vetting bar: one of part107_insured | part107_ir_insured | ir_l2_expert.
    credential_level: Mapped[str] = mapped_column(
        String(32), nullable=False, default="part107_ir_insured",
    )
    # ITC thermography levels + other certs, e.g. ["ITC-L1", "ITC-L2"].
    certifications: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    # Home base + how far the pilot will travel to a site (for geo matching).
    home_location: Mapped[str | None] = mapped_column(Geometry("POINT", srid=4326))
    service_radius_km: Mapped[float] = mapped_column(Float, nullable=False, default=160.0)
    # Q3: substation flights are a separate vetting track (NERC CIP awareness).
    accepts_substation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # D1 revenue-share markup model (nullable until a fee is negotiated).
    pilot_fee_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    platform_markup_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), default=Decimal("20"))
    # active | inactive | pending.
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")

    # The GiST index on home_location is created automatically by geoalchemy2
    # for the Geometry column (name: idx_pilots_home_location) under
    # create_all, and explicitly in the 0016 migration for prod.
    __table_args__ = (
        Index("idx_pilots_status", "status"),
    )


class ManagedFlightRequest(Base, TimestampMixin):
    """A customer's request to have a platform pilot fly a managed inspection
    (Move #4 α.2).

    ORG-scoped (unlike :class:`Pilot`): the request belongs to the customer
    org, while the ``pilot_id`` it targets is platform-shared. Phase 1 routes
    every request to the founder (pilot #1), who accepts/declines by email.
    """
    __tablename__ = "managed_flight_requests"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    inspection_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("inspections.id", ondelete="CASCADE"),
        nullable=False,
    )
    # RESTRICT: a pilot with live dispatch requests can't be hard-deleted
    # (set them inactive instead).
    pilot_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("pilots.id", ondelete="RESTRICT"),
        nullable=False,
    )
    requested_by_user_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
    )
    # requested | accepted | declined | completed | cancelled.
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="requested")
    notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("idx_managed_flight_requests_org", "organization_id"),
        Index("idx_managed_flight_requests_inspection", "inspection_id"),
    )


class Site(Base, TimestampMixin):
    __tablename__ = "sites"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    vertical: Mapped[VerticalType] = mapped_column(
        _pg_enum(VerticalType), nullable=False, default=VerticalType.SOLAR
    )
    location_text: Mapped[str | None] = mapped_column(String(512))
    centroid: Mapped[str | None] = mapped_column(Geometry("POINT", srid=4326))
    boundary: Mapped[str | None] = mapped_column(Geometry("POLYGON", srid=4326))
    capacity_mw: Mapped[float | None] = mapped_column(Float)
    commissioned_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    module_count: Mapped[int | None] = mapped_column(Integer)
    module_wp: Mapped[int | None] = mapped_column(Integer)  # watts per module
    # Substation-only classification per IEEE 1247 + NERC CIP-011-3.
    # Nullable on solar sites; required on substation sites at the service
    # layer (validation in app/services/site_service.py). Mirrors the
    # operator-side `site.toml [substation].nerc_cip_classification`.
    nerc_cip_classification: Mapped[NercCipClassification | None] = mapped_column(
        _pg_enum(NercCipClassification), nullable=True,
    )
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)
    # EPC / contractor that built this site — addressee of the post-commissioning
    # punch-list. Nullable; SET NULL on contractor delete (the site outlives the
    # EPC record). See docs/scoping/epc-punch-list-arc-2026-07-02.md.
    contractor_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("contractors.id", ondelete="SET NULL"),
        nullable=True,
    )

    organization = relationship("Organization", back_populates="sites")
    contractor = relationship("Contractor", back_populates="sites")
    assets = relationship("Asset", back_populates="site", cascade="all, delete-orphan")
    inspections = relationship("Inspection", back_populates="site", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_sites_org", "organization_id"),
    )


class UserSiteAssignment(Base):
    """Per-site access for field_tech users (the mobile app). A field_tech sees
    only the sites they're assigned to; other roles stay org-wide. See
    docs/scoping/mobile-app-phase0-access-sync-2026-07-02.md."""
    __tablename__ = "user_site_assignments"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    site_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_id", "site_id", name="uq_user_site_assignment"),
        Index("idx_user_site_assignment_user", "user_id"),
        Index("idx_user_site_assignment_site", "site_id"),
    )


class DefectDeletion(Base):
    """Tombstone: a defect was deleted. Lets the mobile offline client prune it
    on sync (field_sync_service returns these as `deleted_ids`). Recorded on the
    explicit DELETE /defects/{id} path. `defect_id` is a plain UUID (not an FK —
    the row it points at is gone). See
    docs/scoping/mobile-app-phase0-access-sync-2026-07-02.md D-b."""
    __tablename__ = "defect_deletions"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    defect_id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False)
    site_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False
    )
    deleted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    __table_args__ = (
        Index("idx_defect_deletions_site_time", "site_id", "deleted_at"),
    )


class Asset(Base, TimestampMixin):
    __tablename__ = "assets"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    site_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("sites.id", ondelete="CASCADE"),
        nullable=False,
    )
    parent_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="CASCADE"),
    )
    # external_id: customer's ID (e.g., INV4-CB12-S7-M18) — important for CMMS mapping.
    # For substation BAY assets, this carries the operator-side
    # `SubstationDetection.bay_id` string verbatim (e.g.
    # "Bay 4 / 138kV / Breaker 4-3"). G1.γ ingestion will look up
    # `(site_id, asset_type=BAY, external_id=bay_id_string)` to map
    # operator-side detections to SaaS Assets. The `UniqueConstraint
    # ('site_id', 'external_id')` below makes the lookup unambiguous.
    external_id: Mapped[str | None] = mapped_column(String(255))
    asset_type: Mapped[AssetType] = mapped_column(_pg_enum(AssetType), nullable=False)
    name: Mapped[str | None] = mapped_column(String(255))
    geometry: Mapped[str | None] = mapped_column(Geometry("GEOMETRY", srid=4326))
    metadata_json: Mapped[dict] = mapped_column(JSONB, default=dict, name="metadata")

    site = relationship("Site", back_populates="assets")
    parent = relationship("Asset", remote_side="Asset.id", backref="children")
    defects = relationship("Defect", back_populates="asset")
    readings = relationship("InverterReading", back_populates="asset")

    __table_args__ = (
        Index("idx_assets_site", "site_id"),
        Index("idx_assets_parent", "parent_id"),
        Index("idx_assets_external_id", "site_id", "external_id"),
        UniqueConstraint("site_id", "external_id", name="uq_asset_external_per_site"),
    )


class Inspection(Base, TimestampMixin):
    __tablename__ = "inspections"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    site_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("sites.id", ondelete="CASCADE"),
        nullable=False,
    )
    inspection_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[InspectionStatus] = mapped_column(
        _pg_enum(InspectionStatus), default=InspectionStatus.DRAFT, nullable=False
    )
    # ADR-0033 PR-4b: the edge's own stable idempotency key for this
    # inspection (`site.toml [detect].mission_id`). Nullable — every
    # inspection created before this column existed (and any created via
    # the ordinary human `POST /inspections` flow, which has no edge
    # mission concept) keeps external_ref = NULL. Paired with `site_id`
    # in `uq_inspections_site_external_ref` below: Postgres treats every
    # NULL as distinct for a unique constraint, so any number of NULL
    # rows can coexist per site — only two rows sharing the SAME
    # (site_id, external_ref) collide. That's what makes
    # `POST /inspections/resolve` a real create-or-get: the edge always
    # supplies its mission_id, so re-running the same mission resolves
    # back to the same Inspection row instead of duplicating it.
    external_ref: Mapped[str | None] = mapped_column(String(255))
    # routine vs post_commissioning (values from InspectionType). VARCHAR not
    # pg-enum (leads/quote precedent #235 — avoids the ALTER TYPE dance when
    # adding types later). server_default 'routine' so existing rows + every
    # current flow are unchanged.
    inspection_type: Mapped[str] = mapped_column(
        String(32),
        default=InspectionType.ROUTINE.value,
        server_default=InspectionType.ROUTINE.value,
        nullable=False,
    )
    pilot_name: Mapped[str | None] = mapped_column(String(255))
    drone_model: Mapped[str | None] = mapped_column(String(255))
    thermal_sensor: Mapped[str | None] = mapped_column(String(255))
    rgb_sensor: Mapped[str | None] = mapped_column(String(255))
    flight_altitude_m: Mapped[float | None] = mapped_column(Float)
    gsd_cm: Mapped[float | None] = mapped_column(Float)
    ambient_temp_c: Mapped[float | None] = mapped_column(Float)
    irradiance_w_m2: Mapped[float | None] = mapped_column(Float)
    wind_speed_ms: Mapped[float | None] = mapped_column(Float)
    sky_conditions: Mapped[str | None] = mapped_column(String(255))
    capture_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    capture_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    orthomosaic_thermal_url: Mapped[str | None] = mapped_column(String(1024))
    orthomosaic_rgb_url: Mapped[str | None] = mapped_column(String(1024))
    raw_imagery_url: Mapped[str | None] = mapped_column(String(1024))
    processing_log: Mapped[dict] = mapped_column(JSONB, default=dict)

    site = relationship("Site", back_populates="inspections")
    defects = relationship("Defect", back_populates="inspection", cascade="all, delete-orphan")
    reports = relationship("Report", back_populates="inspection", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_inspections_site_date", "site_id", "inspection_date"),
        Index("idx_inspections_status", "status"),
        # ADR-0033 PR-4b: the edge->cloud create-or-get idempotency key.
        # NULLs don't collide (see the `external_ref` column comment
        # above), so this is safe to add without touching any existing row.
        UniqueConstraint(
            "site_id", "external_ref", name="uq_inspections_site_external_ref"
        ),
    )


class DefectType(Base):
    """Taxonomy table. Seeded per vertical."""
    __tablename__ = "defect_types"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    vertical: Mapped[VerticalType] = mapped_column(_pg_enum(VerticalType), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)  # e.g., "hotspot_multi"
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    iec_reference: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text)
    default_severity: Mapped[int] = mapped_column(Integer, default=3)

    __table_args__ = (
        UniqueConstraint("vertical", "code", name="uq_defect_type_vertical_code"),
    )


class Defect(Base, TimestampMixin):
    __tablename__ = "defects"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    inspection_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("inspections.id", ondelete="CASCADE"),
        nullable=False,
    )
    asset_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="SET NULL"),
    )
    defect_type_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("defect_types.id"),
        nullable=False,
    )
    # severity: 1=INFO, 2=LOW, 3=MEDIUM, 4=HIGH, 5=CRITICAL.
    # Integer (not Postgres enum) so range queries and arithmetic work.
    # Named constants live in app/services/correlation_rules.py::Severity.
    #
    # ⛔⛔ ASCENDING: **5 IS THE WORST**. There is a SECOND 1-5 integer scale in
    # this platform that means the opposite, and confusing them would put the
    # most dangerous fault on site into the tier the UI labels "Info".
    #
    #   this field          1 = Info          ... 5 = Critical   (ascending)
    #   `danger_rank`       1 = MOST dangerous ... 5 = LEAST      (descending)
    #     (config/iec_thresholds.toml, the owner's FIRE-RISK ranking)
    #
    # `junction_box` is danger_rank 1 — the most dangerous class the platform
    # defines — and a naive `severity = danger_rank` would file it as severity
    # 1, INFO. Nothing converts between them today: `danger_rank` stops at the
    # P0-P3 work-order tier in `tnv/classify.py`, and the CMMS payload sends
    # severity as a STRING. This comment exists for whoever wires the cloud
    # publish path, because that is where the two first meet.
    #
    # 🔑 If a conversion is ever needed it is `6 - danger_rank`, and it belongs
    # in ONE named function, not inline at a call site. See
    # `app/services/correlation_rules.py::severity_from_danger_rank`.
    severity: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[DefectStatus] = mapped_column(
        _pg_enum(DefectStatus), default=DefectStatus.NEW, nullable=False
    )
    location: Mapped[str | None] = mapped_column(Geometry("POINT", srid=4326))
    delta_temp_c: Mapped[float | None] = mapped_column(Float)
    affected_module_count: Mapped[int] = mapped_column(Integer, default=1)
    thermal_image_url: Mapped[str | None] = mapped_column(String(1024))
    rgb_image_url: Mapped[str | None] = mapped_column(String(1024))
    estimated_power_loss_kw: Mapped[float | None] = mapped_column(Float)
    estimated_annual_loss_usd: Mapped[float | None] = mapped_column(Float)
    confidence: Mapped[float | None] = mapped_column(Float)  # 0-1
    recommended_action: Mapped[str | None] = mapped_column(Text)
    correlation_notes: Mapped[list] = mapped_column(JSONB, default=list)
    notes: Mapped[str | None] = mapped_column(Text)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_by: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Substation per-defect NERC CIP classification (G1.γ.1, 2026-06-24).
    # Nullable: solar defects + any defect the operator hasn't classified
    # have NULL. Drives role-gated reads: viewers see NULL or 'public';
    # admins see everything. Mirrors operator-side
    # `SubstationDetection.nerc_cip_classification`.
    nerc_cip_classification: Mapped[NercCipClassification | None] = mapped_column(
        _pg_enum(NercCipClassification), nullable=True,
    )
    # Operator-side `SubstationDetection.detection_id`. Enables
    # idempotent batch ingestion via UniqueConstraint with inspection_id.
    source_detection_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), nullable=True,
    )
    # The asset identifier the EDGE claimed, kept verbatim alongside the
    # `asset_id` it resolved to (`bay_id_text` for substation, module external
    # id for solar).
    #
    # 🔴 WHY IT IS STORED AT ALL. It used to be consumed to resolve `asset_id`
    # and then discarded. When #588 revealed that every substation finding
    # reporting coordinates had been linked to nothing, a backfill was
    # IMPOSSIBLE: the bay id each defect had named existed nowhere in the
    # platform — not on the row, not in the retained request (there is none),
    # not in the audit log (`extra` is `{}`). The only "repair" available would
    # have been to invent links by spatially matching bay polygons, which is
    # exactly the rule ADR-0033 D5 declined for that vertical.
    #
    # 🔑 It also makes an unmapped defect DIAGNOSABLE rather than merely blank:
    #   asset_id NULL + this set  -> it named a bay/module we do not have
    #   asset_id NULL + this NULL -> it never named one
    # Two very different problems that looked identical before.
    asset_external_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    # Customer-visibility gate (org-hierarchy PR 5). Default True: a finding
    # is visible to the customer as soon as it exists; Terranova staff can
    # unpublish (set False) a specific defect (sensitive / draft / disputed).
    # Non-staff reads filter to visible_to_customer=True; staff see all.
    visible_to_customer: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
    #: 🔴 WHAT PRODUCED THIS FINDING. The ingest receivers READ `model_version`
    #: to run the publishability gate and then THREW IT AWAY — it was never
    #: passed to the `Defect(...)` constructor. So for every finding already in
    #: the database, including every census finding, the question "which model
    #: produced this?" had no answer.
    #:
    #: ⚠️ NULL on every pre-existing row, and that is honest: the value was
    #: never stored, so there is nothing to backfill from. A default would
    #: invent provenance for findings whose provenance is genuinely unknown.
    model_version: Mapped[str | None] = mapped_column(String(128))

    # "Field proposes, office confirms" (owner decision 2026-09-15). A field
    # technician may PROPOSE that a finding is not a defect / a duplicate /
    # needs another visit; an office role CONFIRMS or REJECTS. The proposal
    # never changes `status` — only the review does, so a customer-facing
    # status can never move on a single unsupervised tap.
    #
    # The proposal stamps are an EVENT, not a status shadow: `_at` moves only
    # when the value changes (the outbox replays every write). The review
    # stamps stay on the row after rejection, because the audit row alone
    # cannot carry the evidence — that is the #588 "backfill impossible"
    # lesson above.
    field_assessment: Mapped[FieldAssessment | None] = mapped_column(
        _pg_enum(FieldAssessment), nullable=True,
    )
    field_assessment_by: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    field_assessment_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    field_assessment_reason: Mapped[str | None] = mapped_column(Text)
    field_assessment_review: Mapped[FieldAssessmentReview | None] = mapped_column(
        _pg_enum(FieldAssessmentReview), nullable=True,
    )
    field_assessment_reviewed_by: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    field_assessment_reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    # The second signature itself: who moved the finding to `dismissed`. Set
    # on entry to DISMISSED and cleared on exit, exactly like `acknowledged_*`.
    dismissed_by: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    inspection = relationship("Inspection", back_populates="defects")
    asset = relationship("Asset", back_populates="defects")
    defect_type = relationship("DefectType")

    __table_args__ = (
        Index("idx_defects_inspection", "inspection_id"),
        Index("idx_defects_asset", "asset_id"),
        Index("idx_defects_severity", "severity"),
        Index("idx_defects_status", "status"),
        Index(
            "idx_defects_nerc_cip",
            "nerc_cip_classification",
            postgresql_where=text("nerc_cip_classification IS NOT NULL"),
        ),
        # The office queue: proposals nobody has reviewed yet. ⚠️ The
        # migration-drift guard does NOT compare partial-index predicates
        # (measured 2026-09-15), so this text and 0035's must be kept equal
        # by hand.
        Index(
            "idx_defects_field_assessment_pending",
            "inspection_id",
            postgresql_where=text(
                "field_assessment IS NOT NULL AND field_assessment_review IS NULL"
            ),
        ),
        UniqueConstraint(
            "inspection_id", "source_detection_id",
            name="uq_defects_source_detection_per_inspection",
        ),
    )


class InverterReading(Base):
    """Time-series production data. Append-only, no updated_at.

    BigInteger PK: SCADA cadences (5-min × hundreds of strings × multi-tenant)
    can blow past the 2.1B-row 32-bit ceiling; the cost of a wider PK here is
    negligible compared to a mid-prod migration.
    """
    __tablename__ = "inverter_readings"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    asset_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="CASCADE"),
        nullable=False,
    )
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    kw_output: Mapped[float] = mapped_column(Float, nullable=False)
    expected_kw: Mapped[float | None] = mapped_column(Float)
    irradiance_w_m2: Mapped[float | None] = mapped_column(Float)
    ambient_temp_c: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str | None] = mapped_column(String(64))

    asset = relationship("Asset", back_populates="readings")

    __table_args__ = (Index("idx_readings_asset_time", "asset_id", "timestamp"),)


class Report(Base, TimestampMixin):
    """Generated PDFs are immutable. Regenerating creates a new version."""
    __tablename__ = "reports"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    inspection_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("inspections.id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    pdf_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    generated_by: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    template_version: Mapped[str | None] = mapped_column(String(32))

    inspection = relationship("Inspection", back_populates="reports")

    __table_args__ = (Index("idx_reports_inspection", "inspection_id"),)


class ReportJob(Base):
    """Async PDF-render job. Enqueue → worker claims via SKIP LOCKED
    → renders → marks completed with report_id (or failed with
    error_message).

    Status lifecycle: pending → claimed → rendering → completed | failed.
    (`claimed` is the brief window between claim and start_of_render;
    useful for observability, distinct from `rendering` which means
    WeasyPrint is running.)

    Multi-tenant isolation: `organization_id` denormalized here so the
    poll endpoint can org-scope without joining through Inspection→Site
    on every read.
    """
    __tablename__ = "report_jobs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    inspection_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("inspections.id", ondelete="CASCADE"),
        nullable=False,
    )
    organization_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    requested_by: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # VARCHAR (not PG enum) per leads/quotes precedent — avoids the
    # ALTER TYPE dance when new statuses are added.
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)
    report_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("reports.id", ondelete="SET NULL")
    )
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Worker-lease bookkeeping (matches migration 0011).
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_by: Mapped[str | None] = mapped_column(String(128))

    inspection = relationship("Inspection")
    report = relationship("Report", foreign_keys=[report_id])
    requested_by_user = relationship("User", foreign_keys=[requested_by])

    __table_args__ = (
        # Partial index: SKIP LOCKED claim query hits this on every worker
        # tick. Tiny hot index regardless of table growth.
        Index(
            "idx_report_jobs_pending",
            "created_at",
            postgresql_where=text("status = 'pending'"),
        ),
        Index(
            "idx_report_jobs_org_status",
            "organization_id",
            "status",
            text("created_at DESC"),
        ),
        Index(
            "idx_report_jobs_stuck",
            "claimed_at",
            postgresql_where=text("status IN ('claimed', 'rendering')"),
        ),
    )


class FeedbackSubmission(Base, TimestampMixin):
    __tablename__ = "feedback_submissions"
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id")
    )
    organization_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("organizations.id")
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[dict] = mapped_column(JSONB, default=dict)


class Lead(Base):
    """Free-first-flight intake lead. Pre-customer; no org context yet.

    Self-documents who/when/what so it doubles as its own audit trail
    (audit_log requires NOT NULL organization_id; leads don't have one).
    """
    __tablename__ = "leads"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    email: Mapped[str] = mapped_column(String(256), nullable=False)
    # `vertical` is one of: solar / substation / both. VARCHAR (not a PG
    # enum) so we can add new verticals without an ALTER TYPE dance;
    # matches the audit_log.action vocabulary precedent.
    vertical: Mapped[str] = mapped_column(String(32), nullable=False)
    capacity_mw: Mapped[float | None] = mapped_column(Float)
    location: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="new")
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="pricing_page")
    reviewed_by: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewer_note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("idx_leads_created_at", "created_at"),
        Index("idx_leads_email", "email"),
        Index("idx_leads_status", "status"),
    )


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    # RESTRICT, not CASCADE (0031): deleting an org used to erase its entire
    # audit trail — including, silently, the entry for the deletion itself.
    # The audit log is evidence; it outlives the tenant.
    organization_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    user_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_label: Mapped[str | None] = mapped_column(String(256))
    method: Mapped[str] = mapped_column(String(8), nullable=False)
    path: Mapped[str] = mapped_column(String(512), nullable=False)
    resource_type: Mapped[str | None] = mapped_column(String(64))
    resource_id: Mapped[UUID | None] = mapped_column(PgUUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(64))
    # `metadata` is a reserved name on SQLAlchemy Base, so the JSONB column
    # is `extra` here and `extra` in the migration.
    extra: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    __table_args__ = (
        # DESC to match what the migration actually created. A plain
        # composite would serve the same "newest first, per org" queries via
        # a backward scan, so rebuilding this index on a live audit_log buys
        # nothing — the declaration was the thing out of step.
        Index("idx_audit_log_org_timestamp", "organization_id",
              text("timestamp DESC")),
        Index("idx_audit_log_resource", "resource_type", "resource_id"),
        Index("idx_audit_log_user", "user_id", postgresql_where="user_id IS NOT NULL"),
    )


class Quote(Base):
    """Sales-team-on-site quote. Pre-customer; the customer typically
    doesn't have an Organization row yet (quotes precede signup).

    Status + vertical are VARCHAR not PG enum, matching the leads
    precedent — lets us add new statuses without ALTER TYPE dances.

    `pdf_s3_key` populated by PR β.2 (PDF render); nullable here.
    """
    __tablename__ = "quotes"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )
    created_by: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    customer_name: Mapped[str] = mapped_column(String(256), nullable=False)
    customer_email: Mapped[str] = mapped_column(String(256), nullable=False)
    customer_company: Mapped[str | None] = mapped_column(String(256))
    customer_location: Mapped[str] = mapped_column(String(256), nullable=False)
    vertical: Mapped[str] = mapped_column(String(32), nullable=False)
    inputs: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    tier_base_amount_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    total_amount_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    pdf_s3_key: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    # Customer-portal attach + e-sign (org-hierarchy PR 6). NULL until staff
    # attaches the quote to a customer org; once attached the customer can view
    # it in the portal and accept it. accepted_* + signature_name record the
    # typed-signature acceptance (not a cryptographic signature in v1).
    organization_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    accepted_by: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    signature_name: Mapped[str | None] = mapped_column(String(256), nullable=True)

    line_items: Mapped[list["QuoteLineItem"]] = relationship(
        "QuoteLineItem",
        back_populates="quote",
        order_by="QuoteLineItem.position",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    # The sales rep / pilot who created the quote. Eager-loaded so PDF
    # render (sync code) can read rep.full_name + rep.email without a
    # separate async session round-trip. Nullable because the FK is
    # ON DELETE SET NULL — historical quotes survive rep account deletion.
    created_by_user: Mapped["User | None"] = relationship(
        "User",
        foreign_keys=[created_by],
        lazy="selectin",
    )

    __table_args__ = (
        # Present in the database since 0021 but never declared here, so the
        # drift check proposed DROPPING it. It backs every per-tenant quote
        # query (quote_service.list, document_service) and Postgres does not
        # auto-index foreign keys — the model was wrong, not the database.
        Index("idx_quotes_organization", "organization_id"),
        Index("idx_quotes_status_created", "status", text("created_at DESC")),
        Index("idx_quotes_customer_email", "customer_email"),
        Index("idx_quotes_expires_at", "expires_at"),
    )


class QuoteLineItem(Base):
    """Per-quote line item (positive charges or negative discounts)."""
    __tablename__ = "quote_line_items"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    quote_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("quotes.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String(256), nullable=False)
    amount_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    quote: Mapped["Quote"] = relationship("Quote", back_populates="line_items")

    __table_args__ = (
        Index("idx_quote_line_items_quote_position", "quote_id", "position"),
    )


class Invoice(Base):
    """Customer invoice — org-scoped, optionally generated from an accepted
    quote (org-hierarchy PR 7). Lives at the sub-org level; a parent org sees
    its children's invoices via accessible_org_ids (Q5). Manual paid/unpaid
    tracking — no payment processor in v1. The human-readable invoice number
    is derived from `id` at the schema layer (INV-000NN)."""
    __tablename__ = "invoices"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )
    # RESTRICT, not CASCADE (0031): deleting an org used to destroy its
    # invoices. A financial record outlives the tenant it was raised against.
    organization_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Nullable: an invoice can be raised manually or from an accepted quote.
    quote_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("quotes.id", ondelete="SET NULL"), nullable=True
    )
    # draft | sent | paid | void
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    amount_total_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    line_items: Mapped[list["InvoiceLineItem"]] = relationship(
        "InvoiceLineItem",
        back_populates="invoice",
        order_by="InvoiceLineItem.position",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    __table_args__ = (
        Index("idx_invoices_org", "organization_id"),
        # 🔴 A quote may carry at most ONE live invoice. Nothing enforced this,
        # so POSTing /invoices/from-quote/{id} twice billed the customer twice —
        # two invoices, two totals, both payable, and nothing linking them.
        #
        # Partial rather than absolute: voiding is the normal accounting way to
        # cancel an invoice (you do not delete it), and after a void the quote
        # must stay re-invoiceable. An absolute constraint would let a single
        # misclick strand the quote forever and force a hand-built replacement
        # carrying no `quote_id` — severing the invoice from what the customer
        # actually signed. Excluding voided rows blocks the double-billing
        # without creating that trapdoor.
        Index(
            "uq_invoices_quote_id_live",
            "quote_id",
            unique=True,
            postgresql_where=text("quote_id IS NOT NULL AND status <> 'void'"),
        ),
    )


class InvoiceLineItem(Base):
    """Per-invoice line item."""
    __tablename__ = "invoice_line_items"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    invoice_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String(256), nullable=False)
    amount_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    invoice: Mapped["Invoice"] = relationship("Invoice", back_populates="line_items")

    __table_args__ = (
        Index("idx_invoice_line_items_invoice_position", "invoice_id", "position"),
    )
