"""Defect CRUD, scoped via Inspection → Site → Organization.

NERC CIP role gating (G1.γ.1, 2026-06-24)
-----------------------------------------
Substation defects carry per-defect `nerc_cip_classification`
(BCSI / CEII / public / unknown / NULL). Viewers see only `public`
or `NULL` defects; admins + analysts + field_techs see everything.
The filter is applied at the SQL layer (so list pagination counts
match what's visible) and at the single-fetch layer (so a viewer
hitting `/defects/{id}` on a BCSI defect gets 404, not 403 — same
information-theoretic isolation as multi-tenant boundaries).
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.db.models import (
    Asset, AssetType, Defect, DefectDeletion, DefectStatus, DefectType,
    FieldAssessment, FieldAssessmentReview, Inspection, InspectionStatus,
    NercCipClassification, Site, VerticalType,
)
from app.ingestion.asset_matcher import match_defects_to_assets_batch
from app.ingestion.storage import ObjectStore
from app.middleware.errors import AppError
from app.schemas.defect import (
    AssetCrumb, AssetPath, DefectCreate, DefectRead, DefectUpdate,
    SubstationDefectBatchIngest, SubstationDefectBatchResult,
)
from app.schemas.inspection_findings import (
    DetectionFindingsBatchIngest, DetectionFindingsBatchResult,
)
from app.services._geo import geopoint_to_ewkt, wkb_to_geopoint


#: Roles that bypass the NERC CIP gate. Viewers and field_techs are
#: read-only on the customer-facing surface; only admins + analysts
#: have the workflow need (compliance review, defect triage) for
#: BCSI/CEII visibility. Field techs walk public bays only.
_ROLES_BYPASSING_NERC_CIP_GATE: frozenset[str] = frozenset({"admin", "analyst"})


def _user_can_see_classified(user_role: str | None) -> bool:
    """A user can see BCSI/CEII defects iff their role is in the gate-
    bypass set. Unknown roles (None or unrecognized strings) default
    to denied — fail closed."""
    return user_role in _ROLES_BYPASSING_NERC_CIP_GATE


def classified_visibility_clause(user_role: str | None, vertical):
    """The NERC CIP predicate, in ONE place, for every surface that reads defects.

    Returns a SQLAlchemy clause, or ``None`` when the role bypasses the gate.

    `vertical` accepts either a :class:`VerticalType` (callers that already hold
    the site) or ``Site.vertical`` (queries that join Site) so multi-site and
    single-site callers share one definition rather than each writing their own.

    🔴 WHY THIS EXISTS. The gate was implemented only inside this module's
    `list` and `get`. Three other surfaces read the same Defect rows and applied
    no CIP filter at all: `field_sync_service` (GET /field/sites/{id}/sync),
    `punch_list_service` (punch-list.csv/.pdf) and `correlation_service`. Each
    carries a "Customer-visibility gate (PR 5)" comment in exactly the spot this
    predicate belongs — the two gates were added together and only one was
    applied everywhere. A viewer refused a BCSI defect on /defects could
    download the same defect, with GPS coordinates, from punch-list.csv.

    ⚠️ AND THE DEFAULT WAS OPEN. `nerc_cip_classification` is nullable, and
    NULL meant "visible to everyone". On the ingest path the field is optional
    (`inspection_findings.py`: `str | None = None`), so a substation batch that
    simply omits it landed entirely outside the gate. NULL is now treated as
    CLASSIFIED on substation-vertical sites — the platform's own rule is that
    substation imagery is BCSI until cleared, and this makes the code agree.

    🔑 It is NOT treated as classified elsewhere, and that is deliberate rather
    than a compromise: `site_service._validate_nerc_cip_field` REJECTS the field
    with a 422 on any non-substation site, so every solar defect has NULL. A
    blanket "NULL means classified" would hide every solar defect from every
    viewer and field tech on the platform.
    """
    if _user_can_see_classified(user_role):
        return None

    public = Defect.nerc_cip_classification == NercCipClassification.PUBLIC
    unclassified = Defect.nerc_cip_classification.is_(None)

    if isinstance(vertical, VerticalType):
        # Caller holds the site: decide in Python.
        if vertical == VerticalType.SUBSTATION:
            return public
        return or_(public, unclassified)

    # Query joins Site: decide in SQL, per row.
    return or_(public, and_(unclassified, vertical != VerticalType.SUBSTATION))


async def ensure_cip_visible(
    session: AsyncSession, d: Defect, user_role: str | None
) -> None:
    """Raise 404 when `user_role` may not see this defect's CIP class.

    Viewers and field_techs hitting a BCSI/CEII/uncleared defect get 404, the
    same information-theoretic isolation as the multi-tenant boundary —
    discriminating 403 from 404 would leak existence.

    ⚠️ The vertical is loaded rather than assumed: an UNCLASSIFIED defect on a
    substation site is "not cleared yet", not "public", and an older check let
    exactly that case through.

    🔑 THIS LIVES OUTSIDE `_load` ON PURPOSE — `_load` has no `user_role` — which
    means every caller of `_load` must invoke it explicitly, and `update` did
    not. That was invisible while PATCH was admin/analyst-only (both bypass the
    gate), and became a live read bypass the moment `field_tech` was admitted:
    PATCH returned the full record, including freshly signed BCSI image URLs,
    for a defect whose GET correctly 404s. Call this from EVERY path that loads
    a defect for a non-bypassing role.
    """
    if _user_can_see_classified(user_role):
        return
    vertical = await session.scalar(
        select(Site.vertical)
        .join(Inspection, Inspection.site_id == Site.id)
        .where(Inspection.id == d.inspection_id)
    )
    cls = d.nerc_cip_classification
    blocked = (
        cls is not None and cls != NercCipClassification.PUBLIC
    ) or (cls is None and vertical == VerticalType.SUBSTATION)
    if blocked:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Defect not found")


def _status_from_str(v: str) -> DefectStatus:
    try:
        return DefectStatus(v)
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid defect status: {v}",
        ) from e


def _enum_value(v):
    return v.value if hasattr(v, "value") else v


def _assessment_from_str(v: str) -> FieldAssessment:
    try:
        return FieldAssessment(v)
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid field_assessment: {v} (must be one of "
            f"{', '.join(a.value for a in FieldAssessment)})",
        ) from e


def _review_from_str(v: str) -> FieldAssessmentReview:
    try:
        return FieldAssessmentReview(v)
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid field_assessment_review: {v} (must be one of "
            f"{', '.join(r.value for r in FieldAssessmentReview)})",
        ) from e


def _nerc_cip_from_str(v: str) -> NercCipClassification:
    try:
        return NercCipClassification(v)
    except ValueError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid nerc_cip_classification: {v} "
            f"(must be one of BCSI / CEII / public / unknown)",
        ) from e


def _to_read(d: Defect) -> DefectRead:
    return DefectRead(
        id=d.id,
        inspection_id=d.inspection_id,
        asset_id=d.asset_id,
        defect_type_id=d.defect_type_id,
        severity=d.severity,
        status=d.status.value if hasattr(d.status, "value") else d.status,
        location=wkb_to_geopoint(d.location),
        delta_temp_c=d.delta_temp_c,
        affected_module_count=d.affected_module_count,
        thermal_image_url=d.thermal_image_url,
        rgb_image_url=d.rgb_image_url,
        estimated_power_loss_kw=d.estimated_power_loss_kw,
        estimated_annual_loss_usd=d.estimated_annual_loss_usd,
        confidence=d.confidence,
        recommended_action=d.recommended_action,
        notes=d.notes,
        correlation_notes=d.correlation_notes or [],
        acknowledged_at=d.acknowledged_at,
        acknowledged_by=d.acknowledged_by,
        resolved_at=d.resolved_at,
        field_assessment=_enum_value(d.field_assessment),
        field_assessment_by=d.field_assessment_by,
        field_assessment_at=d.field_assessment_at,
        field_assessment_reason=d.field_assessment_reason,
        field_assessment_review=_enum_value(d.field_assessment_review),
        field_assessment_reviewed_by=d.field_assessment_reviewed_by,
        field_assessment_reviewed_at=d.field_assessment_reviewed_at,
        dismissed_by=d.dismissed_by,
        dismissed_at=d.dismissed_at,
        nerc_cip_classification=(
            d.nerc_cip_classification.value
            if d.nerc_cip_classification is not None
            else None
        ),
        source_detection_id=d.source_detection_id,
        asset_external_id=d.asset_external_id,
        visible_to_customer=d.visible_to_customer,
        created_at=d.created_at,
        updated_at=d.updated_at,
    )


async def _verify_inspection_in_org(
    session: AsyncSession, org_id: UUID, inspection_id: UUID
) -> None:
    result = await session.execute(
        select(Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(Inspection.id == inspection_id, Site.organization_id == org_id)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")


async def resolve_org_for_inspection(
    session: AsyncSession, inspection_id: UUID
) -> UUID:
    """The `organization_id` that owns `inspection_id`, via the
    Inspection -> Site join.

    Used by the edge->cloud ingest routes' service-token auth path
    (ADR-0033 PR-4a, `app.middleware.auth.require_role_or_service`): a
    service-authenticated call carries no user row, so the org a service
    call writes into is derived from the *target* inspection itself —
    never from the caller, which is a single platform-wide credential,
    not a per-org one. 404s exactly like `_load`/`_verify_inspection_in_org`
    when the id doesn't resolve — a service caller pointed at a bad or
    foreign inspection_id gets the same "not found" a human would, not a
    different error shape that would leak whether the id exists under a
    different org.
    """
    result = await session.execute(
        select(Site.organization_id)
        .join(Inspection, Inspection.site_id == Site.id)
        .where(Inspection.id == inspection_id)
    )
    org_id = result.scalar_one_or_none()
    if org_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")
    return org_id


async def list_for_org(
    session: AsyncSession,
    org_ids: set[UUID],
    site_id: UUID | None,
    inspection_id: UUID | None,
    severity_min: int | None,
    status_filter: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
    page: int,
    page_size: int,
    user_role: str | None = None,
    visible_sites: set[UUID] | None = None,
    is_staff: bool = False,
    pending_field_assessment: bool = False,
) -> tuple[list[DefectRead], int]:
    base = (
        select(Defect)
        .join(Inspection, Defect.inspection_id == Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(Site.organization_id.in_(org_ids))
    )
    # The office queue: proposals nobody has answered. Applied to `base` so the
    # pagination total matches what is listed. Same predicate as the partial
    # index `idx_defects_field_assessment_pending`.
    if pending_field_assessment:
        base = base.where(
            Defect.field_assessment.is_not(None),
            Defect.field_assessment_review.is_(None),
        )
    if visible_sites is not None:
        base = base.where(Inspection.site_id.in_(visible_sites))
    # Customer-visibility gate (PR 5): everyone except Terranova staff sees
    # only visible-to-customer defects.
    if not is_staff:
        base = base.where(Defect.visible_to_customer.is_(True))
    if site_id is not None:
        base = base.where(Inspection.site_id == site_id)
    if inspection_id is not None:
        base = base.where(Defect.inspection_id == inspection_id)
    if severity_min is not None:
        base = base.where(Defect.severity >= severity_min)
    if status_filter is not None:
        base = base.where(Defect.status == _status_from_str(status_filter))
    if date_from is not None:
        base = base.where(Defect.created_at >= date_from)
    if date_to is not None:
        base = base.where(Defect.created_at <= date_to)
    # NERC CIP gate. Filter is on the subquery so the pagination count
    # matches what's visible. Site is already joined above, so the
    # per-row vertical decides whether NULL means "unclassified" or
    # "not cleared yet" — see `classified_visibility_clause`.
    cip = classified_visibility_clause(user_role, Site.vertical)
    if cip is not None:
        base = base.where(cip)

    total = (
        await session.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()
    result = await session.execute(
        base.order_by(Defect.severity.desc(), Defect.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return [_to_read(d) for d in result.scalars().all()], total


async def get(
    session: AsyncSession,
    org_ids: set[UUID],
    defect_id: UUID,
    user_role: str | None = None,
    visible_sites: set[UUID] | None = None,
    is_staff: bool = False,
) -> DefectRead:
    d = await _load(session, org_ids, defect_id, visible_sites, is_staff=is_staff)
    await ensure_cip_visible(session, d, user_role)
    return _to_read(d)


async def create(
    session: AsyncSession, org_id: UUID, payload: DefectCreate
) -> DefectRead:
    await _verify_inspection_in_org(session, org_id, payload.inspection_id)

    data = payload.model_dump(exclude_unset=True)
    inspection_id = data.pop("inspection_id")
    status_val = _status_from_str(data.pop("status", "new"))
    location = data.pop("location", None)
    location_ewkt = (
        f"SRID=4326;POINT({location['lng']} {location['lat']})"
        if location is not None
        else None
    )
    nerc_cip = data.pop("nerc_cip_classification", None)
    nerc_cip_val = _nerc_cip_from_str(nerc_cip) if nerc_cip is not None else None

    defect = Defect(
        inspection_id=inspection_id,
        status=status_val,
        location=location_ewkt,
        nerc_cip_classification=nerc_cip_val,
        **data,
    )
    session.add(defect)
    await session.commit()
    await session.refresh(defect)
    return _to_read(defect)


# ---------------------------------------------------------------------------
# Batch ingestion for operator-side substation detections (G1.γ.1)
# ---------------------------------------------------------------------------


async def batch_ingest_substation_defects(
    session: AsyncSession,
    org_id: UUID,
    inspection_id: UUID,
    payload: SubstationDefectBatchIngest,
) -> SubstationDefectBatchResult:
    """Insert operator-side `SubstationDetection` records as Defects.

    Per-defect resolution:
      1. `defect_type_code` → look up `DefectType` row for vertical=substation
      2. `bay_id_text` → look up `Asset` where `(site_id, asset_type=BAY,
         external_id=bay_id_text)` per the G1.β contract
      3. `(inspection_id, source_detection_id)` already exists → skip (idempotent)
      4. Otherwise insert

    Per-row errors are collected + returned in `errors`; the batch is
    committed as a whole at the end (no all-or-nothing semantics — a
    bad row doesn't abort the good ones).
    """
    # --- Hard gate 1 (ADR-0033 decision 3) -------------------------------
    # 🔴 THIS RECEIVER HAD NO GATE AT ALL until 2026-09-08. The only thing
    # keeping `-candidate` substation findings out of the multi-tenant cloud
    # database was that no edge code called the endpoint — an absence of
    # callers, not a control. The first sender anyone wrote would have
    # inherited an open door.
    #
    # ⛔ IT MATTERS MORE HERE THAN ON THE SOLAR PATH. Substation imagery and
    # detection records are BCSI under NERC CIP-011, and
    # `compliance/frameworks/data_leakage_prevention.md` classifies BCSI to a
    # cloud sub-service as a PROHIBITED channel — not a restricted one.
    if payload.publishability.unpublishable:
        raise AppError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="UNPUBLISHABLE_BATCH",
            message=(
                "Envelope is marked unpublishable; refusing the batch. "
                "Nothing was inserted."
            ),
            details={
                "unpublishable_reasons":
                    payload.publishability.unpublishable_reasons,
            },
        )

    # --- Hard gate 2 (belt-and-suspenders, ADR-0033 decision 3) -----------
    # Never trust the client's own `unpublishable` flag alone: re-derive the
    # verdict per finding, server-side, from the payload itself. Identical
    # rule and identical function as the solar receiver — deliberately shared
    # rather than re-implemented, because a second copy of a security check is
    # a second copy that can drift.
    non_prod_model_versions = sorted(
        {
            item.model_version
            for item in payload.defects
            if not _is_publishable_model_version(item.model_version)
        }
    )
    if non_prod_model_versions:
        raise AppError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="UNPUBLISHABLE_BATCH",
            message=(
                "One or more substation defects carry a non-production "
                "model_version (missing a '-prod' suffix on every '+'-joined "
                "component); refusing the batch. Nothing was inserted."
            ),
            details={
                "unpublishable_reasons": [
                    f"model_version {mv!r} is not publishable"
                    for mv in non_prod_model_versions
                ],
            },
        )

    # Verify the inspection belongs to the org + grab its site_id for
    # the bay lookup.
    insp_result = await session.execute(
        select(Inspection.id, Inspection.site_id)
        .join(Site, Inspection.site_id == Site.id)
        .where(Inspection.id == inspection_id, Site.organization_id == org_id)
    )
    insp_row = insp_result.one_or_none()
    if insp_row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")
    site_id = insp_row.site_id

    # Pre-load the defect_type taxonomy for substation; cheap (~15 rows).
    type_rows = await session.execute(
        select(DefectType.id, DefectType.code).where(
            DefectType.vertical == VerticalType.SUBSTATION
        )
    )
    type_id_by_code = {r.code: r.id for r in type_rows.all()}

    # Pre-load existing source_detection_ids on this inspection for
    # idempotency.
    existing_rows = await session.execute(
        select(Defect.source_detection_id).where(
            Defect.inspection_id == inspection_id,
            Defect.source_detection_id.is_not(None),
        )
    )
    existing_source_ids = {r.source_detection_id for r in existing_rows.all()}

    inserted = 0
    skipped_duplicate = 0
    errors: list[dict] = []

    for item in payload.defects:
        try:
            if item.source_detection_id in existing_source_ids:
                skipped_duplicate += 1
                continue

            defect_type_id = type_id_by_code.get(item.defect_type_code)
            if defect_type_id is None:
                errors.append({
                    "source_detection_id": str(item.source_detection_id),
                    "error": (
                        f"defect_type_code {item.defect_type_code!r} not in "
                        f"substation taxonomy (run migration 0005 if missing)"
                    ),
                })
                continue

            bay_result = await session.execute(
                select(Asset.id).where(
                    Asset.site_id == site_id,
                    Asset.asset_type == AssetType.BAY,
                    Asset.external_id == item.bay_id_text,
                )
            )
            asset_id = bay_result.scalar_one_or_none()
            if asset_id is None:
                errors.append({
                    "source_detection_id": str(item.source_detection_id),
                    "error": (
                        f"bay_id_text {item.bay_id_text!r} not found as an "
                        f"Asset.external_id with asset_type=BAY on this site "
                        f"(create the BAY asset via POST /api/v1/assets first)"
                    ),
                })
                continue

            location_ewkt = None
            if item.location is not None:
                loc = item.location.model_dump()
                location_ewkt = f"SRID=4326;POINT({loc['lng']} {loc['lat']})"

            nerc_cip_val = _nerc_cip_from_str(item.nerc_cip_classification)

            defect = Defect(
                inspection_id=inspection_id,
                asset_id=asset_id,
                defect_type_id=defect_type_id,
                severity=item.severity,
                status=DefectStatus.NEW,
                location=location_ewkt,
                delta_temp_c=item.delta_temp_c,
                confidence=item.confidence,
                recommended_action=item.recommended_action,
                notes=item.notes,
                nerc_cip_classification=nerc_cip_val,
                # Same reason as the census path: #820 gave this receiver a
                # publishability gate that READS `model_version`, and a value
                # read for a gate and then discarded leaves the row unable to
                # say what produced it.
                model_version=item.model_version,
                source_detection_id=item.source_detection_id,
                # Kept verbatim beside the id it resolved to (see the column
                # comment in models.py). This path ERRORS when the bay is not
                # found, so here it is always set and always resolvable — the
                # value is provenance rather than a diagnosis.
                asset_external_id=item.bay_id_text,
            )
            session.add(defect)
            # Track the just-added source_id so a duplicate within the
            # same batch is skipped on the second occurrence.
            existing_source_ids.add(item.source_detection_id)
            inserted += 1
        except HTTPException as exc:
            # _nerc_cip_from_str etc. raise these for invalid enum values.
            errors.append({
                "source_detection_id": str(item.source_detection_id),
                "error": str(exc.detail),
            })

    await session.commit()
    return SubstationDefectBatchResult(
        inserted=inserted,
        skipped_duplicate=skipped_duplicate,
        errors=errors,
    )


# ---------------------------------------------------------------------------
# Batch ingestion for edge-analyzed detection findings (ADR-0033 PR-3)
# ---------------------------------------------------------------------------

#: Ported from `tnv/detect.py::PUBLISHABLE_STAGE_SUFFIXES`. `tnv` cannot be
#: imported from `terranova.backend` (separate deployables — the edge laptop
#: vs. the cloud service), so this is a deliberate copy, not an import. Keep
#: it byte-for-byte in sync with `tnv/detect.py::_is_publishable_model_version`
#: (and its siblings in `tnv/substation.py` / `tnv/agriculture.py` /
#: `tnv/methane.py`, which are themselves kept in lockstep by
#: `tests/test_invariants.py` on the edge side).
_PUBLISHABLE_STAGE_SUFFIXES = ("-prod",)


def _is_publishable_model_version(mv: str) -> bool:
    """Return True iff every ``"+"``-joined component of ``mv`` ends in a
    publishable stage suffix (``-prod``).

    Belt-and-suspenders re-check (ADR-0033 decision 3): the receiver never
    trusts the envelope's own `publishability.unpublishable` flag alone — a
    compromised or buggy edge client could send `unpublishable=False`
    alongside a `-candidate`/`-scaffold` `model_version`. This function
    independently re-derives the verdict per finding.

    Mirrors `tnv/detect.py::_is_publishable_model_version` exactly: split on
    ``"+"``, strip any ``"<role>:"`` prefix per component (cosmetic — a
    prefix can't change what a string *ends with*), require every component
    to end with a suffix in `_PUBLISHABLE_STAGE_SUFFIXES`.
    """
    components = mv.split("+")
    for component in components:
        _role, _, stage_carrier = component.rpartition(":")
        if not any(stage_carrier.endswith(s) for s in _PUBLISHABLE_STAGE_SUFFIXES):
            return False
    return True


async def _resolve_asset_ids(
    session: AsyncSession,
    site_id: UUID,
    vertical: VerticalType,
    findings: Sequence,
) -> list[UUID | None]:
    """The asset each finding links to, positionally aligned with `findings`.

    🔑 ADR-0033 D5 IN ONE PLACE: **spatial for solar, text-id for substation.**
    The rationale in the ADR is that module external-ids are rarely populated at
    utility scale while geometry always is — and, in the other direction, that
    substation bays are identified by `bay_id` text.

    🔴 THE BUG THIS FIXES. The strategy used to be chosen by WHETHER A LOCATION
    WAS PRESENT, not by the vertical: `if location -> spatial(MODULE)
    elif external_id -> text-id`. The spatial arm hardcoded `AssetType.MODULE`
    even on a substation site, which has no MODULE assets, so a substation
    finding carrying a location matched nothing — and because the arms were
    `if/elif` it never fell through to its `bay_id`. Every substation finding
    that reported coordinates landed UNMAPPED even when it carried a perfectly
    good bay id, which is exactly the field D5 says to use.

    Two batched queries at most, whatever the batch size: one per 1000 points
    for the spatial arm, one IN-query for the distinct external ids.
    """
    out: list[UUID | None] = [None] * len(findings)
    if not findings:
        return out

    # Substation: text-id only, and the id names a BAY.
    if vertical == VerticalType.SUBSTATION:
        by_external = await _resolve_external_ids(
            session, site_id, AssetType.BAY,
            {f.asset_external_id for f in findings if f.asset_external_id},
        )
        for i, f in enumerate(findings):
            if f.asset_external_id:
                out[i] = by_external.get(f.asset_external_id)
        return out

    # Solar (and any future vertical): spatial on MODULE, with the text-id
    # fallback the original applied when a finding carried no location at all.
    located = [
        (i, f.location.lat, f.location.lng)
        for i, f in enumerate(findings)
        if f.location is not None
    ]
    if located:
        matched = await match_defects_to_assets_batch(
            session, site_id,
            [(lat, lng) for (_i, lat, lng) in located],
            asset_type=AssetType.MODULE,
        )
        for (i, _lat, _lng), asset_id in zip(located, matched):
            out[i] = asset_id

    unlocated = {
        f.asset_external_id
        for f in findings
        if f.location is None and f.asset_external_id
    }
    if unlocated:
        by_external = await _resolve_external_ids(
            session, site_id, AssetType.MODULE, unlocated
        )
        for i, f in enumerate(findings):
            if f.location is None and f.asset_external_id:
                out[i] = by_external.get(f.asset_external_id)
    return out


async def _resolve_external_ids(
    session: AsyncSession,
    site_id: UUID,
    asset_type: AssetType,
    external_ids: set[str],
) -> dict[str, UUID]:
    """Resolve a set of `external_id`s to asset ids in ONE query.

    Missing ids are simply absent from the mapping, so the caller's `.get()`
    yields None — the same "unmapped, not an error" outcome the per-finding
    `scalar_one_or_none()` produced.
    """
    if not external_ids:
        return {}
    rows = await session.execute(
        select(Asset.external_id, Asset.id).where(
            Asset.site_id == site_id,
            Asset.asset_type == asset_type,
            Asset.external_id.in_(external_ids),
        )
    )
    return {external_id: asset_id for external_id, asset_id in rows.all()}


async def batch_ingest_detection_findings(
    session: AsyncSession,
    org_id: UUID,
    inspection_id: UUID,
    payload: DetectionFindingsBatchIngest,
) -> DetectionFindingsBatchResult:
    """Insert edge-analyzed `DetectionFindingIngestItem` records as Defects.

    The cloud receiver for the edge->cloud detection-ingest contract
    (ADR-0033, PR-3). Mirrors `batch_ingest_substation_defects`; vertical-
    generic (ADR-0033 decision 2) so the same endpoint can eventually serve
    the substation path too. Differences from the substation receiver:

    1. **Publishability hard-gate, first, before any row is inserted**
       (ADR-0033 decision 3). Two independent checks, either one refuses the
       *whole* batch with a typed 422 (nothing inserted — not a warn-and-
       continue; this is a platform hard-gate):
         a. `payload.publishability.unpublishable is True` — the edge's own
            `detect_summary` verdict.
         b. Belt-and-suspenders: every finding's `model_version` re-checked
            server-side via `_is_publishable_model_version`. Catches a
            spoofed/buggy `unpublishable=False` riding a non-`-prod` model.
    2. **Vertical + taxonomy**: `Inspection` carries no `vertical` column of
       its own; `Site.vertical` (non-nullable, defaults `SOLAR`) is the
       source of truth, resolved via the same Inspection->Site join used for
       the org check. `defect_type_code` is resolved against that vertical's
       taxonomy.
    3. **Asset match is vertical-generic** (ADR-0033 D5): spatial match
       (`asset_matcher.match_defect_to_asset`, `AssetType.MODULE`) when
       `item.location` is present; else text-id match
       (`Asset.external_id == item.asset_external_id`, filtered to the BAY
       asset type for substation and MODULE otherwise) when
       `item.asset_external_id` is present; else the row is inserted with
       `asset_id=None` — unmapped is allowed, not an error (mirrors an
       unmapped Terra defect).
    4. Carries the solar-only fields the substation path lacks:
       `affected_module_count`, `estimated_power_loss_kw`,
       `estimated_annual_loss_usd`, `thermal_image_url`, `rgb_image_url`.

    Idempotent via the existing `(inspection_id, source_detection_id)`
    unique constraint — no migration. Per-row errors (e.g. an unknown
    `defect_type_code`) are collected in `errors`; a bad row doesn't abort
    the batch. Financials + severity are edge-computed and ingested verbatim
    (ADR-0033 D6) — never recomputed here.
    """
    # --- Hard gate 1: the envelope's own publishability verdict. ---------
    if payload.publishability.unpublishable:
        raise AppError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="UNPUBLISHABLE_BATCH",
            message=(
                "Envelope is marked unpublishable; refusing the batch. "
                "Nothing was inserted."
            ),
            details={
                "unpublishable_reasons": payload.publishability.unpublishable_reasons,
            },
        )

    # --- Hard gate 2 (belt-and-suspenders, ADR-0033 decision 3): never ----
    # trust the client's own `unpublishable` flag alone — independently
    # re-check every finding's model_version server-side.
    non_prod_model_versions = sorted(
        {
            item.model_version
            for item in payload.findings
            if not _is_publishable_model_version(item.model_version)
        }
    )
    if non_prod_model_versions:
        raise AppError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="UNPUBLISHABLE_BATCH",
            message=(
                "One or more findings carry a non-production model_version "
                "(missing a '-prod' suffix on every '+'-joined component); "
                "refusing the batch. Nothing was inserted."
            ),
            details={
                "unpublishable_reasons": [
                    f"model_version {mv!r} is not publishable"
                    for mv in non_prod_model_versions
                ],
            },
        )

    # Verify the inspection belongs to the org + grab the ORM row (mutated
    # below, ADR-0033 PR-7) + its site's vertical.
    insp_result = await session.execute(
        select(Inspection, Site.vertical)
        .join(Site, Inspection.site_id == Site.id)
        .where(Inspection.id == inspection_id, Site.organization_id == org_id)
    )
    insp_row = insp_result.one_or_none()
    if insp_row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")
    inspection, vertical = insp_row
    site_id = inspection.site_id

    # Pre-load the defect_type taxonomy for this site's vertical.
    type_rows = await session.execute(
        select(DefectType.id, DefectType.code).where(
            DefectType.vertical == vertical
        )
    )
    type_id_by_code = {r.code: r.id for r in type_rows.all()}

    # Pre-load existing source_detection_ids on this inspection for
    # idempotency.
    existing_rows = await session.execute(
        select(Defect.source_detection_id).where(
            Defect.inspection_id == inspection_id,
            Defect.source_detection_id.is_not(None),
        )
    )
    existing_source_ids = {r.source_detection_id for r in existing_rows.all()}

    # 🔴 TWO N+1s USED TO LIVE IN THE LOOP BELOW, AND THE STRATEGY WAS WRONG
    # FOR SUBSTATIONS. Every finding with a location ran `match_defect_to_asset`
    # — two spatial queries each — and every finding with an
    # `asset_external_id` ran its own SELECT; ~40k findings meant ~80k round
    # trips in one request. Worse, the arm was chosen by whether a location was
    # present rather than by the vertical, so substation findings were matched
    # against MODULE assets that do not exist there. Both are now decided once,
    # in `_resolve_asset_ids`, which implements ADR-0033 D5.
    #
    # 🔑 RESOLVED BEFORE THE LOOP RATHER THAN RESTRUCTURING IT. Splitting the
    # loop into decide-then-build would reorder `errors`: unknown-taxonomy rows
    # are appended during the decision and invalid-NERC-CIP rows during the
    # build, so a two-pass version emits all of the first kind before any of the
    # second. The edge reads that list. Pre-resolving keeps the loop, its
    # ordering and its within-batch duplicate handling exactly as they were —
    # every finding is resolved, including ones later skipped as duplicates,
    # which costs nothing inside a batched query.
    resolved_asset_ids = await _resolve_asset_ids(
        session, site_id, vertical, payload.findings
    )

    inserted = 0
    skipped_duplicate = 0
    errors: list[dict] = []

    for idx, item in enumerate(payload.findings):
        try:
            if item.source_detection_id in existing_source_ids:
                skipped_duplicate += 1
                continue

            defect_type_id = type_id_by_code.get(item.defect_type_code)
            if defect_type_id is None:
                errors.append({
                    "source_detection_id": str(item.source_detection_id),
                    "error": (
                        f"defect_type_code {item.defect_type_code!r} not in "
                        f"{vertical.value} taxonomy"
                    ),
                })
                continue

            # Asset match, decided once per batch by vertical (ADR-0033 D5):
            # spatial for solar, text-id for substation, else unmapped — which
            # is not an error row.
            asset_id: UUID | None = resolved_asset_ids[idx]

            location_ewkt = geopoint_to_ewkt(item.location)

            nerc_cip_val = (
                _nerc_cip_from_str(item.nerc_cip_classification)
                if item.nerc_cip_classification is not None
                else None
            )

            defect = Defect(
                inspection_id=inspection_id,
                asset_id=asset_id,
                defect_type_id=defect_type_id,
                severity=item.severity,
                status=DefectStatus.NEW,
                location=location_ewkt,
                delta_temp_c=item.delta_temp_c,
                affected_module_count=item.affected_module_count,
                thermal_image_url=item.thermal_image_url,
                rgb_image_url=item.rgb_image_url,
                estimated_power_loss_kw=item.estimated_power_loss_kw,
                estimated_annual_loss_usd=item.estimated_annual_loss_usd,
                # 🔴 STORE WHAT THE GATE JUST CHECKED. `model_version` was read
                # to decide whether this batch may be stored at all, then
                # discarded — so no ingested finding recorded what produced it.
                #
                # ⚠️ The substation receiver's item has no `model_version` until
                # #820 adds it; wiring that one belongs in that PR, not here.
                model_version=item.model_version,
                confidence=item.confidence,
                recommended_action=item.recommended_action,
                nerc_cip_classification=nerc_cip_val,
                source_detection_id=item.source_detection_id,
                # 🔑 Stored EVEN WHEN it resolved to nothing — that is the case
                # worth being able to see. `asset_id` NULL with this set means
                # the edge named an asset we do not have; NULL with this NULL
                # means it named none. #588 stayed invisible because those two
                # were indistinguishable.
                asset_external_id=item.asset_external_id,
            )
            session.add(defect)
            # Track the just-added source_id so a duplicate within the same
            # batch is skipped on the second occurrence.
            existing_source_ids.add(item.source_detection_id)
            inserted += 1
        except HTTPException as exc:
            # _nerc_cip_from_str raises this for an invalid enum value.
            errors.append({
                "source_detection_id": str(item.source_detection_id),
                "error": str(exc.detail),
            })

    # ADR-0033 PR-7: an accepted batch (both hard gates already passed
    # above, so this line is unreachable for a refusal) IS the processed
    # signal — the edge did the processing; the cloud receiving its final
    # findings is what "processed" means here. This applies even to a
    # 0-findings batch (`payload.findings == []`): a publishable run that
    # found nothing is still a legitimate, complete inspection — a
    # zero-defect YoY point, not a still-draft one. Without this flip the
    # Inspection stays InspectionStatus.DRAFT forever (`resolve_or_create`
    # deliberately leaves it there between the handshake and this call),
    # and `site_yoy_service.get_site_yoy` / the customer trend — both of
    # which filter on PROCESSED by design — would never surface it.
    #
    # EXCEPTION: an ALL-ERRORED batch (nothing inserted AND per-row errors —
    # e.g. every finding carried an unknown defect_type_code) was NOT actually
    # processed; leaving it DRAFT keeps it out of the trend rather than
    # surfacing a misleading clean zero-defect point, and the errors are
    # returned for the edge to fix. A genuine 0-findings publishable run
    # (inserted==0, no errors), a partial success (inserted>0 with some
    # errors), and an idempotent all-duplicate replay (already PROCESSED) all
    # still flip.
    if not (inserted == 0 and errors):
        inspection.status = InspectionStatus.PROCESSED
    await session.commit()
    return DetectionFindingsBatchResult(
        inserted=inserted,
        skipped_duplicate=skipped_duplicate,
        errors=errors,
    )


#: Defect fields a `field_tech` may write. A technician closes out the work
#: they were dispatched to do; they do not re-grade it. `severity`, `asset_id`
#: and `recommended_action` stay with the office, so a field write can never
#: silently rewrite the finding the customer was sent. What the technician
#: CAN say about the finding itself goes through `field_assessment` — a
#: proposal the office answers with `field_assessment_review`, which is
#: deliberately NOT in this set.
FIELD_TECH_WRITABLE_FIELDS = frozenset({
    "status", "notes", "field_assessment", "field_assessment_reason",
})

#: Statuses a `field_tech` may set. NEW is included so the mobile app's Undo
#: works — without it a mis-tap is unrecoverable in the field. WORK_ORDERED
#: and IN_PROGRESS are office dispatch states and stay out.
#:
#: ⛔ DISMISSED IS OUT (owner decision 2026-09-15, "field proposes, office
#: confirms"). #847 admitted it so a false positive would not be laundered
#: into `resolved`; that is now `field_assessment="not_a_defect"`, and the
#: office's confirmation is what moves the status. A finding cannot acquire a
#: "not real" label from one unsupervised tap.
FIELD_TECH_STATUSES = frozenset({
    DefectStatus.NEW,
    DefectStatus.ACKNOWLEDGED,
    DefectStatus.RESOLVED,
})

#: What confirming each assessment DOES to the status. "Not a defect" and
#: "duplicate" both retire the finding; "needs revisit" sends it back out.
_CONFIRMED_ASSESSMENT_STATUS: dict[FieldAssessment, DefectStatus] = {
    FieldAssessment.NOT_A_DEFECT: DefectStatus.DISMISSED,
    FieldAssessment.DUPLICATE: DefectStatus.DISMISSED,
    FieldAssessment.NEEDS_REVISIT: DefectStatus.WORK_ORDERED,
}


#: The audit-log `action` a status transition earns. Keyed by the status
#: ENTERED; leaving a status is not an action of its own (NEW is entered by
#: the mobile Undo and by an office reopen alike — both are "reopen").
_TRANSITION_ACTIONS: dict[DefectStatus, str] = {
    DefectStatus.NEW: "reopen",
    DefectStatus.ACKNOWLEDGED: "acknowledge",
    DefectStatus.WORK_ORDERED: "work_order",
    DefectStatus.IN_PROGRESS: "start_work",
    DefectStatus.RESOLVED: "resolve",
    DefectStatus.DISMISSED: "dismiss",
}


def transition_action(
    status_from: DefectStatus | str | None,
    status_to: DefectStatus | str | None,
) -> str:
    """The audit-log action for moving a defect from `status_from` to
    `status_to`; ``"update"`` when the status did not move.

    A repeat of the same status is an *update*, not a second *resolve*: the
    mobile outbox replays `{"status": "resolved"}` on every sync, and the
    audit log must not read as though the technician resolved the finding
    three times. The row still carries `status_from == status_to` in
    `extra`, so the replay is visible without being miscounted.
    """
    if status_to is None:
        return "update"
    to = DefectStatus(status_to)
    if status_from is not None and DefectStatus(status_from) == to:
        return "update"
    return _TRANSITION_ACTIONS[to]


async def update(
    session: AsyncSession,
    org_id: UUID,
    defect_id: UUID,
    payload: DefectUpdate,
    actor_user_id: UUID,
    *,
    user_role: str | None = None,
    visible_sites: set[UUID] | None = None,
    writable_fields: frozenset[str] | None = None,
    allowed_statuses: frozenset[DefectStatus] | None = None,
    audit: dict | None = None,
    field_actor: bool = False,
) -> DefectRead:
    """Update a defect.

    `field_actor` says the caller is a field technician. It decides who may
    write which half of "field proposes, office confirms": only a field actor
    may record or withdraw a `field_assessment`; only a non-field actor may
    answer it with `field_assessment_review`. Confirming sets the status
    itself (`_CONFIRMED_ASSESSMENT_STATUS`); rejecting stamps the row and
    leaves the status alone. A field actor with an unreviewed assessment on
    a finding may not resolve it — withdraw first (409).

    `visible_sites` is the per-site gate (`site_access.visible_site_ids`):
    None means org-wide; a set restricts the write to those sites and 404s
    otherwise — the same enforcement every defect READ path already applies.
    Both WRITE surfaces skipped it (this and `attach_photo`); both are gated
    now.

    `writable_fields` / `allowed_statuses`, when given, narrow what this caller
    may change and raise 403 on anything outside them. Both default to None
    (unrestricted), so admin / analyst / staff behaviour is unchanged.

    `user_role` drives the NERC CIP gate — see `ensure_cip_visible`. Passing it
    is not optional for any caller that a non-bypassing role can reach.

    `audit`, when given, is filled in with what this call CHANGED, for the
    caller to attach to the request's audit-log row (`route_audit`):
    ``changed_fields`` (sorted), and when the status was written,
    ``status_from`` / ``status_to`` plus the ``action`` from
    `transition_action`. It is only populated on success — a refused write
    raises before anything changed, and the route records what was
    *requested* on its own.
    """
    d = await _load(session, {org_id}, defect_id, visible_sites=visible_sites)
    await ensure_cip_visible(session, d, user_role)
    data = payload.model_dump(exclude_unset=True)
    status_from = DefectStatus(d.status)
    status_written = False

    # ⚠️ ORDER IS LOAD-BEARING: this check must run BEFORE the `status` block
    # below pops "status" out of `data`. Reorder them and `status` silently
    # leaves the restricted set, becoming writable by any narrowed caller.
    if writable_fields is not None:
        forbidden = sorted(set(data) - writable_fields)
        if forbidden:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Your role may not change: {', '.join(forbidden)}",
            )

    now = datetime.now(timezone.utc)

    # --- The proposal: `field_assessment` (+ reason). Field actors only. -----
    assessment_written = False
    reason_written = False
    assessment_from = _enum_value(d.field_assessment)
    review_from = _enum_value(d.field_assessment_review)
    review_written = False
    if "field_assessment_reason" in data and "field_assessment" not in data:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "field_assessment_reason travels with field_assessment; send both.",
        )
    if "field_assessment" in data:
        raw = data.pop("field_assessment")
        reason = data.pop("field_assessment_reason", None)
        if raw is None and reason is not None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "A withdrawal carries no reason; a reason with a null "
                "field_assessment would be silently discarded.",
            )
        if raw is None:
            # Withdraw. A field actor may only withdraw what the office has
            # not yet answered; the office may clear a REJECTED proposal
            # (the only way to let it be re-made) — but not a CONFIRMED one
            # while the finding still sits in the status that confirmation
            # put it in: that would erase the recorded "why" of a dismissal
            # that stands.
            if d.field_assessment is not None:
                if field_actor and d.field_assessment_review is not None:
                    raise HTTPException(
                        status.HTTP_409_CONFLICT,
                        "The office has already reviewed this assessment; it "
                        "can no longer be withdrawn from the field.",
                    )
                if (
                    d.field_assessment_review == FieldAssessmentReview.CONFIRMED
                    and DefectStatus(d.status)
                    == _CONFIRMED_ASSESSMENT_STATUS[FieldAssessment(d.field_assessment)]
                ):
                    raise HTTPException(
                        status.HTTP_409_CONFLICT,
                        "This assessment was confirmed and the finding is still "
                        "in the status that confirmation set; move the status "
                        "first, then clear the assessment.",
                    )
                if d.field_assessment_review is not None:
                    # A review is being erased with the proposal — say so.
                    review_written = True
                d.field_assessment = None
                d.field_assessment_by = None
                d.field_assessment_at = None
                d.field_assessment_reason = None
                d.field_assessment_review = None
                d.field_assessment_reviewed_by = None
                d.field_assessment_reviewed_at = None
                assessment_written = True
        else:
            new_assessment = _assessment_from_str(raw)
            if not field_actor:
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN,
                    "Only a field technician records a field assessment; the "
                    "office answers it with field_assessment_review.",
                )
            if d.field_assessment == new_assessment:
                # Outbox replay: the timestamp must not move. A fresh reason
                # on the same assessment is a correction, not a new proposal
                # — but only while the office has not answered; after that
                # the reason is part of what was reviewed.
                new_reason = reason.strip() if reason and reason.strip() else None
                if new_reason and new_reason != d.field_assessment_reason:
                    if d.field_assessment_review is not None:
                        raise HTTPException(
                            status.HTTP_409_CONFLICT,
                            "The office has already reviewed this assessment; "
                            "its reason can no longer be changed from the field.",
                        )
                    d.field_assessment_reason = new_reason
                    reason_written = True
            else:
                if d.field_assessment_review is not None:
                    raise HTTPException(
                        status.HTTP_409_CONFLICT,
                        "The office has already reviewed this finding's "
                        "assessment; ask them to clear it before proposing "
                        "another.",
                    )
                if DefectStatus(d.status) == DefectStatus.RESOLVED:
                    # The mirror of the resolve-with-pending 409 below: a
                    # resolved finding with a "not a defect" proposal is the
                    # same contradiction reached from the other side.
                    raise HTTPException(
                        status.HTTP_409_CONFLICT,
                        "This finding is resolved; reopen it before recording "
                        "a field assessment.",
                    )
                if not (reason and reason.strip()):
                    raise HTTPException(
                        status.HTTP_422_UNPROCESSABLE_ENTITY,
                        "field_assessment_reason is required: an assessment "
                        "without a reason is not one anyone can act on.",
                    )
                d.field_assessment = new_assessment
                d.field_assessment_by = actor_user_id
                d.field_assessment_at = now
                d.field_assessment_reason = reason.strip()
                assessment_written = True

    # --- The second signature: `field_assessment_review`. Office only. -----
    if "field_assessment_review" in data:
        raw = data.pop("field_assessment_review")
        if field_actor:
            # Unreachable through the API — `writable_fields` refuses the key
            # first — kept as the in-service statement of the rule for any
            # caller that narrows nothing.
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "A field technician may not review a field assessment.",
            )
        if data.get("status") is not None:
            # Checked for EVERY review payload, replays included: a review
            # sets the status itself, and a status riding alongside could put
            # `resolved` beside "confirmed not a defect".
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "A review sets the status itself; do not send status "
                "alongside field_assessment_review.",
            )
        if raw is None:
            if d.field_assessment_review is not None:
                if (
                    d.field_assessment_review == FieldAssessmentReview.CONFIRMED
                    and DefectStatus(d.status)
                    == _CONFIRMED_ASSESSMENT_STATUS[FieldAssessment(d.field_assessment)]
                ):
                    # Same rule as clearing the assessment: un-reviewing a
                    # confirmation whose status consequence still stands
                    # would put a dismissed finding back in the pending
                    # queue with no review and its dismissal intact.
                    raise HTTPException(
                        status.HTTP_409_CONFLICT,
                        "This review was confirmed and the finding is still in "
                        "the status that confirmation set; move the status "
                        "first, then clear the review.",
                    )
                d.field_assessment_review = None
                d.field_assessment_reviewed_by = None
                d.field_assessment_reviewed_at = None
                review_written = True
        else:
            review = _review_from_str(raw)
            if d.field_assessment is None:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "There is no field assessment on this finding to review.",
                )
            if d.field_assessment_review is not None and d.field_assessment_review != review:
                # A review is final. Flipping confirmed→rejected would leave
                # a dismissal that only existed because of the confirmation;
                # clear the review (null) and review again instead.
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "This assessment has already been reviewed as "
                    f"{_enum_value(d.field_assessment_review)}; clear the "
                    "review first if it must change.",
                )
            if d.field_assessment_review != review:
                d.field_assessment_review = review
                d.field_assessment_reviewed_by = actor_user_id
                d.field_assessment_reviewed_at = now
                review_written = True
                if review == FieldAssessmentReview.CONFIRMED:
                    # The consequence flows through the status block below,
                    # so its stamps (dismissed_*, resolved_*) apply exactly
                    # as they would for a direct office status write.
                    data["status"] = _CONFIRMED_ASSESSMENT_STATUS[
                        FieldAssessment(d.field_assessment)
                    ].value

    if "status" in data and data["status"] is not None:
        new_status = _status_from_str(data.pop("status"))
        if allowed_statuses is not None and new_status not in allowed_statuses:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Your role may not set status: {new_status.value}",
            )
        if (
            field_actor
            and new_status == DefectStatus.RESOLVED
            and new_status != d.status
            and d.field_assessment is not None
            and d.field_assessment_review is None
        ):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This finding has a field assessment awaiting office review; "
                "withdraw it before resolving.",
            )
        if (
            field_actor
            and DefectStatus(d.status) == DefectStatus.DISMISSED
            and new_status != DefectStatus.DISMISSED
        ):
            # The second signature works in both directions. `allowed_statuses`
            # only looks at the status ENTERED; without this a technician
            # could move an office-confirmed "not a defect" to `resolved` —
            # laundering "not real" into "fixed" on one tap. Leaving
            # WORK_ORDERED / IN_PROGRESS for RESOLVED stays allowed: that is
            # the dispatched job the app exists to close out.
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This finding was dismissed by the office; only the office can "
                "reopen it.",
            )
        # Each stamp is set on the way IN to its status and cleared on the way
        # OUT, so a stamp can never outlive the status that justifies it. Both
        # directions read `d.status` — the value BEFORE the reassignment below
        # — so the set and clear conditions are mutually exclusive.
        #
        # The `!=` guards also make a repeat no-op: the mobile outbox can
        # replay the same {"status": "resolved"} after a retry, and that must
        # not move the completion timestamp to the sync time.
        if new_status == DefectStatus.ACKNOWLEDGED and d.status != DefectStatus.ACKNOWLEDGED:
            d.acknowledged_at = datetime.now(timezone.utc)
            d.acknowledged_by = actor_user_id
        if new_status != DefectStatus.ACKNOWLEDGED and d.status == DefectStatus.ACKNOWLEDGED:
            d.acknowledged_at = None
            d.acknowledged_by = None

        if new_status == DefectStatus.RESOLVED and d.status != DefectStatus.RESOLVED:
            d.resolved_at = datetime.now(timezone.utc)
        # Leaving RESOLVED must clear the stamp. The mobile Undo sends
        # status=new; a populated `resolved_at` then rendered "Resolved
        # <date>" on the detail sheet of a defect whose status is `new`.
        if new_status != DefectStatus.RESOLVED and d.status == DefectStatus.RESOLVED:
            d.resolved_at = None
        # The second signature: who retired the finding. Same set-on-entry /
        # clear-on-exit shape as `acknowledged_*`, for the same reason.
        if new_status == DefectStatus.DISMISSED and d.status != DefectStatus.DISMISSED:
            d.dismissed_at = now
            d.dismissed_by = actor_user_id
        if new_status != DefectStatus.DISMISSED and d.status == DefectStatus.DISMISSED:
            d.dismissed_at = None
            d.dismissed_by = None
        d.status = new_status
        status_written = True
    elif "status" in data:
        data.pop("status")

    before = {k: getattr(d, k) for k in data}
    for k, v in data.items():
        setattr(d, k, v)

    # Filled in BEFORE the commit: a lookup that raised here would roll the
    # write back and surface as a 500, which the audit middleware skips —
    # after the commit it would be a committed write with no audit row.
    if audit is not None:
        # CHANGED, not written: a field re-sent with its current value (the
        # outbox replays every write) must not be listed as changed on the
        # same row whose from/to say it did not move.
        changed = {k for k in data if getattr(d, k) != before[k]}
        if status_written and DefectStatus(d.status) != status_from:
            changed.add("status")
        if assessment_written:
            changed.add("field_assessment")
            audit["field_assessment_from"] = assessment_from
            audit["field_assessment_to"] = _enum_value(d.field_assessment)
        if reason_written:
            changed.add("field_assessment_reason")
        if review_written:
            changed.add("field_assessment_review")
            audit["field_assessment_review_from"] = review_from
            audit["field_assessment_review"] = _enum_value(d.field_assessment_review)
        audit["changed_fields"] = sorted(changed)
        if status_written:
            audit["status_from"] = status_from.value
            audit["status_to"] = DefectStatus(d.status).value
        # The status transition names the action when the status moved (a
        # confirmed "not a defect" IS a dismiss); otherwise the proposal or
        # the review does.
        if status_written and DefectStatus(d.status) != status_from:
            audit["action"] = transition_action(status_from, d.status)
        elif assessment_written or reason_written:
            audit["action"] = (
                "field_assess" if d.field_assessment is not None
                else "withdraw_assessment"
            )
        elif review_written:
            audit["action"] = "review_assessment"
        else:
            audit["action"] = "update"

    await session.commit()
    await session.refresh(d)
    return _to_read(d)


async def delete(session: AsyncSession, org_id: UUID, defect_id: UUID) -> None:
    d = await _load(session, {org_id}, defect_id)
    # Tombstone so the mobile offline client can prune this defect on sync.
    site_id = (
        await session.execute(
            select(Inspection.site_id).where(Inspection.id == d.inspection_id)
        )
    ).scalar_one()
    session.add(DefectDeletion(defect_id=d.id, site_id=site_id))
    await session.delete(d)
    await session.commit()


_ASSET_PATH_SQL = text(
    """
    WITH RECURSIVE chain AS (
        SELECT a.id, a.parent_id, a.asset_type, a.name, a.external_id, 0 AS depth
        FROM assets a
        WHERE a.id = :leaf_id
        UNION ALL
        SELECT a.id, a.parent_id, a.asset_type, a.name, a.external_id, c.depth + 1
        FROM assets a
        JOIN chain c ON a.id = c.parent_id
    )
    SELECT id, asset_type, name, external_id
    FROM chain
    ORDER BY depth DESC
    """
)


async def get_asset_path(
    session: AsyncSession, org_ids: set[UUID], defect_id: UUID,
    visible_sites: set[UUID] | None = None,
    is_staff: bool = False,
    user_role: str | None = None,
) -> AssetPath:
    """Walk the parent_id chain from the defect's asset up to the site root.

    The crumbs are bay names and external ids, so this is a read of the
    classified record even though it returns no defect fields — it takes the
    same CIP gate as `get`.
    """
    defect = await _load(session, org_ids, defect_id, visible_sites, is_staff=is_staff)
    await ensure_cip_visible(session, defect, user_role)
    if defect.asset_id is None:
        return AssetPath(defect_id=defect.id, crumbs=[])

    rows = (await session.execute(_ASSET_PATH_SQL, {"leaf_id": str(defect.asset_id)})).all()
    crumbs = [
        AssetCrumb(
            id=r.id,
            asset_type=r.asset_type if isinstance(r.asset_type, str) else r.asset_type.value,
            name=r.name,
            external_id=r.external_id,
        )
        for r in rows
    ]
    return AssetPath(defect_id=defect.id, crumbs=crumbs)


async def attach_photo(
    session: AsyncSession,
    *,
    org_id: UUID,
    defect_id: UUID,
    local_path: Path,
    suffix: str,
    uploader_id: UUID,
    store: ObjectStore,
    visible_sites: set[UUID] | None = None,
    user_role: str | None = None,
) -> DefectRead:
    """Upload a field-tech photo and append an entry to `correlation_notes`.

    Storage key: sites/{site_id}/inspections/{inspection_id}/defects/{defect_id}/photos/{n}{suffix}
    where {n} is the count of existing field_photo notes + 1.

    `visible_sites` applies the same per-site gate as every other defect
    surface. This was already reachable by a `field_tech` and checked no site
    assignment at all, so a technician could attach a photo to any defect in
    the org, including sites they were never sent to.

    `user_role` drives the NERC CIP gate. This path returns the full
    `DefectRead` — including signed image URLs — so without the gate it reads
    a BCSI defect that GET correctly refuses.
    """
    defect = await _load(session, {org_id}, defect_id, visible_sites=visible_sites)
    await ensure_cip_visible(session, defect, user_role)

    # Resolve site_id for the path
    site_id = (
        await session.execute(
            select(Site.id)
            .join(Inspection, Inspection.site_id == Site.id)
            .where(Inspection.id == defect.inspection_id)
        )
    ).scalar_one()

    existing_photos = sum(
        1
        for note in (defect.correlation_notes or [])
        if isinstance(note, dict) and note.get("kind") == "field_photo"
    )
    index = existing_photos + 1
    key = (
        f"sites/{site_id}/inspections/{defect.inspection_id}/defects/"
        f"{defect.id}/photos/{index}{suffix}"
    )
    photo_url = store.upload(local_path, key)

    notes = list(defect.correlation_notes or [])
    notes.append(
        {
            "kind": "field_photo",
            "url": photo_url,
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
            "uploaded_by": str(uploader_id),
        }
    )
    defect.correlation_notes = notes
    flag_modified(defect, "correlation_notes")
    await session.commit()
    await session.refresh(defect)
    return _to_read(defect)


async def _load(
    session: AsyncSession, org_ids: set[UUID], defect_id: UUID,
    visible_sites: set[UUID] | None = None,
    is_staff: bool = False,
) -> Defect:
    stmt = (
        select(Defect)
        .join(Inspection, Defect.inspection_id == Inspection.id)
        .join(Site, Inspection.site_id == Site.id)
        .where(Defect.id == defect_id, Site.organization_id.in_(org_ids))
    )
    if visible_sites is not None:
        stmt = stmt.where(Site.id.in_(visible_sites))
    # Customer-visibility gate (PR 5): non-staff can't load a hidden defect
    # (404, same info-theoretic isolation as the org / NERC-CIP boundaries).
    if not is_staff:
        stmt = stmt.where(Defect.visible_to_customer.is_(True))
    result = await session.execute(stmt)
    d = result.scalar_one_or_none()
    if not d:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Defect not found")
    return d


async def set_visibility(
    session: AsyncSession,
    org_ids: set[UUID],
    defect_id: UUID,
    visible: bool,
) -> DefectRead:
    """Staff-only publish/unpublish of a defect to the customer (PR 5).
    Loads with `is_staff=True` so a currently-hidden defect can be re-shown;
    the route gates this on require_staff and passes all-org access."""
    d = await _load(session, org_ids, defect_id, is_staff=True)
    d.visible_to_customer = visible
    await session.commit()
    await session.refresh(d)
    return _to_read(d)
