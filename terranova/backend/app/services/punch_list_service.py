"""EPC punch-list export — per-defect remediation list for an inspection.

CSV is kept clean (column header + data rows only) so it imports cleanly into
the EPC's CMMS/tracker; the site + EPC context rides in the filename (and the
branded PDF in β.3). Lists ALL defects with severity flagged (D4 — no
low-severity filter). See docs/scoping/epc-punch-list-arc-2026-07-02.md.
"""
from __future__ import annotations

import csv
import io
import re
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


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "site").lower()).strip("-") or "site"


async def build_punch_list_csv(
    session: AsyncSession, *, org_id: UUID, inspection_id: UUID
) -> tuple[str, str]:
    """Build the punch-list CSV for an inspection. Returns (csv_text, filename).
    Org-scoped; raises 404 if the inspection isn't in the caller's org."""
    header = (
        await session.execute(
            select(Inspection, Site, Contractor)
            .join(Site, Inspection.site_id == Site.id)
            .outerjoin(Contractor, Site.contractor_id == Contractor.id)
            .where(Inspection.id == inspection_id, Site.organization_id == org_id)
        )
    ).first()
    if header is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")
    inspection, site, _contractor = header

    defect_rows = (
        await session.execute(
            select(Defect, DefectType.display_name, Asset.external_id, Asset.name)
            .join(DefectType, Defect.defect_type_id == DefectType.id)
            .outerjoin(Asset, Defect.asset_id == Asset.id)
            .where(Defect.inspection_id == inspection_id)
            .order_by(Defect.severity.desc(), Defect.created_at.asc())
        )
    ).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(_COLUMNS)
    for defect, class_name, asset_ext, asset_name in defect_rows:
        gp = wkb_to_geopoint(defect.location)
        status_val = (
            defect.status.value if hasattr(defect.status, "value") else defect.status
        )
        writer.writerow([
            str(defect.id),
            class_name,
            defect.severity,
            asset_ext or asset_name or "",
            gp.lat if gp else "",
            gp.lng if gp else "",
            defect.delta_temp_c if defect.delta_temp_c is not None else "",
            defect.recommended_action or "",
            defect.estimated_annual_loss_usd
            if defect.estimated_annual_loss_usd is not None
            else "",
            status_val,
        ])

    date_str = inspection.inspection_date.date().isoformat()
    filename = f"punch-list-{_slug(site.name)}-{date_str}.csv"
    return buf.getvalue(), filename
