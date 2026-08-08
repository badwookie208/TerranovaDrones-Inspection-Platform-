"""EPC punch-list export — per-defect remediation list for an inspection.

`gather_punch_list` is the shared data layer (used by the CSV here and the
branded PDF in punch_list_pdf.py). CSV is kept clean (column header + data only)
so it imports into the EPC's CMMS/tracker; the site + EPC context rides in the
filename and the PDF header. Lists ALL defects with severity flagged (D4 — no
low-severity filter). See docs/scoping/epc-punch-list-arc-2026-07-02.md.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Asset, Contractor, Defect, DefectType, Inspection, Site
from app.services._geo import wkb_to_geopoint


_COLUMNS = [
    "defect_id", "defect_class", "severity", "asset", "latitude", "longitude",
    "delta_t_c", "recommended_action", "estimated_annual_loss_usd", "status",
]


@dataclass
class PunchListRow:
    defect_id: str
    defect_class: str
    severity: int
    asset: str
    latitude: float | None
    longitude: float | None
    delta_t_c: float | None
    recommended_action: str
    estimated_annual_loss_usd: float | None
    status: str


@dataclass
class PunchListData:
    site_name: str
    capacity_mw: float | None
    epc_name: str | None
    inspection_date: datetime
    rows: list[PunchListRow]

    def filename(self, ext: str) -> str:
        date_str = self.inspection_date.date().isoformat()
        return f"punch-list-{_slug(self.site_name)}-{date_str}.{ext}"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "site").lower()).strip("-") or "site"


from sqlalchemy import true

from app.services.defect_service import classified_visibility_clause


def _cip_clause(user_role, vertical):
    """The shared CIP predicate, or an always-true clause for roles that bypass
    it — so the query builder above stays a single unbroken chain."""
    clause = classified_visibility_clause(user_role, vertical)
    return true() if clause is None else clause


async def gather_punch_list(
    session: AsyncSession,
    *,
    org_ids: set[UUID],
    inspection_id: UUID,
    visible_sites: set[UUID] | None = None,
    user_role: str | None = None,
) -> PunchListData:
    """Load an inspection's site/EPC header + all defect rows (org-scoped).
    Raises 404 if the inspection isn't in the caller's org — or, for a field_tech
    (`visible_sites` not None), not on an assigned site. Shared by CSV + PDF."""
    stmt = (
        select(Inspection, Site, Contractor)
        .join(Site, Inspection.site_id == Site.id)
        .outerjoin(Contractor, Site.contractor_id == Contractor.id)
        .where(Inspection.id == inspection_id, Site.organization_id.in_(org_ids))
    )
    if visible_sites is not None:
        stmt = stmt.where(Site.id.in_(visible_sites))
    header = (await session.execute(stmt)).first()
    if header is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")
    inspection, site, contractor = header

    defect_rows = (
        await session.execute(
            select(Defect, DefectType.display_name, Asset.external_id, Asset.name)
            .join(DefectType, Defect.defect_type_id == DefectType.id)
            .outerjoin(Asset, Defect.asset_id == Asset.id)
            .where(Defect.inspection_id == inspection_id)
            # Customer-visibility gate (PR 5): the punch-list is a customer
            # deliverable — staff-hidden defects are excluded.
            .where(Defect.visible_to_customer.is_(True))
            # NERC CIP gate. This deliverable LEAVES the platform (CSV/PDF to an
            # EPC or contractor) and carries lat/lng per row, so an ungated
            # download is the worst of the three bypasses.
            .where(_cip_clause(user_role, site.vertical))
            .order_by(Defect.severity.desc(), Defect.created_at.asc())
        )
    ).all()

    rows: list[PunchListRow] = []
    for defect, class_name, asset_ext, asset_name in defect_rows:
        gp = wkb_to_geopoint(defect.location)
        rows.append(PunchListRow(
            defect_id=str(defect.id),
            defect_class=class_name,
            severity=defect.severity,
            asset=asset_ext or asset_name or "",
            latitude=gp.lat if gp else None,
            longitude=gp.lng if gp else None,
            delta_t_c=defect.delta_temp_c,
            recommended_action=defect.recommended_action or "",
            estimated_annual_loss_usd=defect.estimated_annual_loss_usd,
            status=(
                defect.status.value
                if hasattr(defect.status, "value")
                else defect.status
            ),
        ))

    return PunchListData(
        site_name=site.name,
        capacity_mw=site.capacity_mw,
        epc_name=contractor.name if contractor else None,
        inspection_date=inspection.inspection_date,
        rows=rows,
    )


async def build_punch_list_csv(
    session: AsyncSession,
    *,
    org_ids: set[UUID],
    inspection_id: UUID,
    visible_sites: set[UUID] | None = None,
    user_role: str | None = None,
) -> tuple[str, str]:
    """Build the punch-list CSV. Returns (csv_text, filename)."""
    data = await gather_punch_list(
        session, org_ids=org_ids, inspection_id=inspection_id,
        visible_sites=visible_sites, user_role=user_role,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(_COLUMNS)
    for r in data.rows:
        writer.writerow([
            r.defect_id, r.defect_class, r.severity, r.asset,
            r.latitude if r.latitude is not None else "",
            r.longitude if r.longitude is not None else "",
            r.delta_t_c if r.delta_t_c is not None else "",
            r.recommended_action,
            r.estimated_annual_loss_usd
            if r.estimated_annual_loss_usd is not None
            else "",
            r.status,
        ])
    return buf.getvalue(), data.filename("csv")
