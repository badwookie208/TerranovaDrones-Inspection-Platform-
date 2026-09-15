from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import GeoPoint
from app.schemas.inspection_findings import PublishabilityBlock
from app.core.object_urls import OptionalSignedObjectUrl
from app.core.object_urls import SignedJsonList


class AssetCrumb(BaseModel):
    """One link in the asset hierarchy chain (deepest first by default)."""
    id: UUID
    asset_type: str
    name: str | None
    external_id: str | None


class AssetPath(BaseModel):
    """Asset hierarchy from a defect's mapped asset up to the site root.

    `crumbs` is ordered root-first (Inverter → Combiner → String → Module).
    Empty if the defect is unmapped (asset_id is NULL).
    """
    defect_id: UUID
    crumbs: list[AssetCrumb]


class DefectBase(BaseModel):
    asset_id: UUID | None = None
    defect_type_id: UUID
    severity: int = Field(..., ge=1, le=5)
    status: str = "new"
    location: GeoPoint | None = None
    delta_temp_c: float | None = None
    affected_module_count: int = Field(1, ge=1)
    thermal_image_url: str | None = None
    rgb_image_url: str | None = None
    estimated_power_loss_kw: float | None = None
    estimated_annual_loss_usd: float | None = None
    confidence: float | None = Field(None, ge=0, le=1)
    recommended_action: str | None = None
    notes: str | None = None
    # Substation-only per-defect NERC CIP classification; null for solar.
    nerc_cip_classification: str | None = None
    # Operator-side detection_id for idempotent batch ingestion.
    source_detection_id: UUID | None = None


class DefectCreate(DefectBase):
    inspection_id: UUID


class DefectUpdate(BaseModel):
    asset_id: UUID | None = None
    severity: int | None = Field(None, ge=1, le=5)
    # Bounded because the raw string is recorded on the audit row of a refused
    # write (`requested_status`); the longest real value is 12 characters, so
    # this only ever refuses junk, and it refuses it with a 422, not by
    # storing it. The pattern also keeps a NUL byte out of the JSONB column —
    # Postgres rejects `U+0000`, and the audit insert failing silently would
    # let a caller erase the record of their own refused attempt.
    status: str | None = Field(None, max_length=32, pattern=r"^[a-z_]+$")
    # Bounded because `notes` is now writable by `field_tech` — a credential
    # that lives on a phone — and flows into the punch list and the sync
    # payload. The backing column is unbounded Text; this is the only limit.
    notes: str | None = Field(None, max_length=4000)
    recommended_action: str | None = None
    # "Field proposes, office confirms." A technician sets `field_assessment`
    # (+ a reason; explicit null withdraws it); an office role answers with
    # `field_assessment_review`. Who may write which is enforced in
    # `defect_service.update`, not here — a schema cannot see the role.
    field_assessment: str | None = Field(None, max_length=32, pattern=r"^[a-z_]+$")
    field_assessment_reason: str | None = Field(None, max_length=4000)
    field_assessment_review: str | None = Field(
        None, max_length=32, pattern=r"^[a-z_]+$"
    )


class DefectRead(DefectBase):
    model_config = ConfigDict(from_attributes=True)
    # Redeclared from DefectBase purely to attach signing to the READ path.
    # DefectBase is also inherited by DefectCreate, and signing there would
    # persist an expiring URL into the database.
    thermal_image_url: OptionalSignedObjectUrl = None
    rgb_image_url: OptionalSignedObjectUrl = None
    id: UUID
    inspection_id: UUID
    correlation_notes: SignedJsonList
    acknowledged_at: datetime | None
    acknowledged_by: UUID | None
    resolved_at: datetime | None
    # No defaults on purpose: `_to_read` is hand-constructed, and an optional
    # field WITH a default would serialise `null` forever if it were left out
    # of the constructor — and no test would fail.
    field_assessment: str | None
    field_assessment_by: UUID | None
    field_assessment_at: datetime | None
    field_assessment_reason: str | None
    field_assessment_review: str | None
    field_assessment_reviewed_by: UUID | None
    field_assessment_reviewed_at: datetime | None
    dismissed_by: UUID | None
    dismissed_at: datetime | None
    #: The asset id the EDGE claimed (substation `bay_id_text`, solar module
    #: external id), kept beside the `asset_id` it resolved to. Lets an operator
    #: tell "named a bay we do not have" from "named none" — before #588 those
    #: were both just a blank asset link.
    asset_external_id: str | None = None
    # Customer-visibility gate (PR 5). Non-staff only ever receive
    # visible-to-customer defects, so for them this is always True; staff
    # see the real value (may be False for an unpublished defect).
    visible_to_customer: bool = True
    created_at: datetime
    updated_at: datetime


class DefectVisibilityUpdate(BaseModel):
    """Staff toggle for a defect's customer visibility (PR 5)."""
    visible: bool


# ---------------------------------------------------------------------------
# Batch ingestion (G1.γ.1 endpoint)
# ---------------------------------------------------------------------------


class SubstationDefectIngestItem(BaseModel):
    """One operator-side `SubstationDetection` projected for SaaS storage.

    Operator-side does the head/component → defect_type_code mapping
    before POSTing so the SaaS just stores what it's told. `bay_id_text`
    is looked up against `Asset.external_id` for `(site_id, asset_type=BAY)`
    per the G1.β round-trip contract.
    """
    source_detection_id: UUID
    defect_type_code: str = Field(..., min_length=1, max_length=64)
    bay_id_text: str = Field(..., min_length=1, max_length=255)
    severity: int = Field(..., ge=1, le=5)
    #: 🔴 REQUIRED, and required is only free TODAY. This receiver had no
    #: publishability information of any kind, so ADR-0033's double gate could
    #: not be applied to it even in principle. Nothing on the edge sends this
    #: envelope yet (verified: zero references in `tnv/`), so making the field
    #: mandatory breaks no caller. Adding it as OPTIONAL would force a choice
    #: between fail-open (a `None` publishes) and a second silent state, on the
    #: BES path of all places.
    model_version: str = Field(..., min_length=1, max_length=128)
    nerc_cip_classification: str
    location: GeoPoint | None = None
    delta_temp_c: float | None = None
    confidence: float | None = Field(None, ge=0, le=1)
    recommended_action: str | None = None
    notes: str | None = None


class SubstationDefectBatchIngest(BaseModel):
    """The substation ingest envelope.

    ⛔ `publishability` IS REQUIRED. Until 2026-09-08 this envelope carried
    no publishability information at all and the receiver applied no gate, so
    the ONLY thing preventing `-candidate` substation findings from reaching the
    multi-tenant cloud database was that no edge code called the endpoint. That
    is not a control; it is an absence of callers.

    It matters more here than on the solar path: substation imagery and
    detection records are BCSI under NERC CIP-011, and
    `compliance/frameworks/data_leakage_prevention.md` classifies BCSI to a
    cloud sub-service as a PROHIBITED channel.
    """

    publishability: PublishabilityBlock
    defects: list[SubstationDefectIngestItem]


class SubstationDefectBatchResult(BaseModel):
    inserted: int
    skipped_duplicate: int
    errors: list[dict]
