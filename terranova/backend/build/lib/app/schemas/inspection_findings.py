from __future__ import annotations

"""Edge→cloud detection-ingest envelope (ADR-0033).

The canonical contract for a real in-house inspection crossing from the edge
(`tnv.delivery`) into the SaaS DB — the wire that ADR-0033 defines. It carries the
**analyzed / classified** findings (IEC class, severity, clustered counts,
financials computed ONCE on the edge — ADR-0033 D6), plus each finding's
`SolarDetection` provenance, plus the `detect_summary` publishability verdict at
the envelope level.

Vertical-generic by design (ADR-0033 decision 2): the same envelope serves the
solar path and the substation path that today has a receiver
(`SubstationDefectIngestItem`) but no edge sender. The receiver (PR-3) hard-refuses
ingestion when the publishability block says the run is not `-prod`
(ADR-0033 decision 3).

This module is the Pydantic side of the contract. `tnv` cannot import
`terranova.backend`, so the edge builder (PR-4) constructs a plain dict conforming
to this shape — keep the two in sync the same way `tnv.delivery.cmms` mirrors its
own consumers. Fixture derived from a REAL analyzed run is deferred to a later PR
(no synthetic fixture — the DJI-Terra lesson).
"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import GeoPoint

#: Bumped on any BREAKING change to the envelope (adding an optional field is NOT
#: breaking — the model ignores unknown fields so a newer edge can talk to an older
#: cloud; removing or renaming a field is). Mirrors `tnv.cmms.TIR_SCHEMA_VERSION`.
FINDINGS_SCHEMA_VERSION = 1


class DetectionFindingIngestItem(BaseModel):
    """One edge-produced, analyzed+classified finding projected for SaaS storage.

    The edge does the `class_slug → defect_type_code` mapping and the IEC severity
    + financials BEFORE POSTing (single source of truth on the edge, ADR-0033 D6),
    so the cloud stores what it is told. Idempotent on `source_detection_id`
    (the existing `Defect (inspection_id, source_detection_id)` unique constraint).

    Asset linkage (ADR-0033 D5) is vertical-specific: solar sends `location` (the
    finding centroid) for a spatial match; substation sends `asset_external_id`
    (the bay id) for a text-id match. The receiver picks the matcher; exactly one
    is expected per vertical.
    """

    # `model_version` trips Pydantic v2's protected `model_` namespace; it is a
    # legitimate provenance field, so opt that guard off for this model.
    model_config = ConfigDict(protected_namespaces=())

    source_detection_id: UUID
    defect_type_code: str = Field(..., min_length=1, max_length=64)
    severity: int = Field(..., ge=1, le=5)
    #: Provenance. The receiver re-checks this against the `-prod` allow-list
    #: server-side (ADR-0033 decision 3) — it never trusts the envelope's own
    #: `unpublishable` flag alone.
    model_version: str = Field(..., min_length=1)

    #: Asset-match inputs (ADR-0033 D5) — solar: `location`; substation: `asset_external_id`.
    location: GeoPoint | None = None
    asset_external_id: str | None = Field(None, max_length=255)

    delta_temp_c: float | None = None
    affected_module_count: int = Field(1, ge=1)
    estimated_power_loss_kw: float | None = None
    estimated_annual_loss_usd: float | None = None
    confidence: float | None = Field(None, ge=0, le=1)
    recommended_action: str | None = None

    #: Confidential imagery (ADR-0033 D2) — references, never bytes. Substation
    #: sends neither; solar only when the tenant DPA authorizes imagery egress.
    thermal_image_url: str | None = None
    rgb_image_url: str | None = None

    #: Substation-only; null for solar.
    nerc_cip_classification: str | None = None


class PublishabilityBlock(BaseModel):
    """The edge `detect_summary` publishability verdict, carried per envelope.

    The receiver HARD-REFUSES ingestion when `unpublishable` is true (ADR-0033
    decision 3): a non-`-prod` run must never populate a customer-visible
    dashboard. `model_versions` lets the server independently re-verify the
    `-prod` suffix rather than trusting `unpublishable` alone.
    """

    unpublishable: bool
    unpublishable_reasons: list[str] = Field(default_factory=list)
    model_versions: list[str] = Field(default_factory=list)


class DetectionFindingsBatchIngest(BaseModel):
    """The canonical edge→cloud ingest envelope (ADR-0033).

    `inspection_id` is NOT in the body — it comes from the path
    (`POST /inspections/{id}/detection-findings`), matching the substation
    receiver's shape. Unknown fields are ignored (default), so adding an optional
    field is non-breaking per `FINDINGS_SCHEMA_VERSION`.
    """

    schema_version: int = FINDINGS_SCHEMA_VERSION
    idempotency_key: str | None = None
    generated_at_utc: str | None = None
    publishability: PublishabilityBlock
    findings: list[DetectionFindingIngestItem]


class DetectionFindingsBatchResult(BaseModel):
    """Receiver outcome. `refused_unpublishable` is the whole-batch typed refusal
    (nothing inserted); `errors` collects per-row failures on an accepted batch."""

    inserted: int
    skipped_duplicate: int
    refused_unpublishable: bool = False
    errors: list[dict] = Field(default_factory=list)
