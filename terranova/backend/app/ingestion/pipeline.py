"""LEGACY Terra-folder ingestion orchestrator — NOT the canonical ingest path.

⚠️ This drives the dead DJI-Terra import (`terranova-ingest` CLI + `legacy_terra_import`,
renamed per ADR-0033 D3). Terra has no PV thermal inspection and never emitted a defect
CSV. The canonical ingest is the edge→cloud analyzed-findings receiver
`POST /inspections/{id}/detection-findings` (ADR-0033). Retained for a future real
third-party CSV export only; do not mistake it for the live path.

Steps:
  1. Scan + parse Terra folder.
  2. Load site; load or create inspection.
  3. Upload orthomosaics.
  4. Load solar defect taxonomy.
  5. For each parsed defect: map type, match to asset, compute financials, insert.
  6. Update inspection status → processed and write processing_log.
  7. Commit (or rollback on any fatal error).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import (
    Defect,
    DefectStatus,
    DefectType,
    Inspection,
    InspectionStatus,
    InspectionType,
    Site,
    VerticalType,
)
from app.ingestion.asset_matcher import match_defects_to_assets_batch
from app.ingestion.financials import FinancialAssumptions, compute_loss
from app.ingestion.storage import ObjectStore
from app.ingestion.legacy_terra_import import (
    map_terra_type,
    parse_defects,
    scan_terra_folder,
)

log = get_logger(__name__)


@dataclass
class IngestionResult:
    inspection_id: UUID
    parsed: int
    inserted: int
    mapped: int
    unmapped: int
    skipped: int
    thermal_url: str | None
    rgb_url: str | None
    estimated_power_loss_kw: float
    estimated_annual_loss_usd: float


async def run_ingestion(
    session: AsyncSession,
    *,
    folder: Path,
    site_id: UUID,
    inspection_id: UUID | None,
    store: ObjectStore,
    inspection_type: InspectionType | None = None,
) -> IngestionResult:
    """Ingest a Terra folder into an inspection.

    `inspection_type` (optional): when set, stamps the created/attached
    inspection's type — pass `POST_COMMISSIONING` for a commissioning-acceptance
    flight so the backend's acceptance grading + banner + report section fire.
    When None, a new inspection keeps the `routine` default and an existing one
    is left unchanged.
    """
    terra = scan_terra_folder(folder)
    log.info(
        "terra_folder_scanned",
        folder=str(folder),
        thermal=str(terra.thermal_ortho_path) if terra.thermal_ortho_path else None,
        rgb=str(terra.rgb_ortho_path) if terra.rgb_ortho_path else None,
        defects_format=terra.defects_format,
    )

    parsed_defects = parse_defects(terra)
    log.info("defects_parsed", count=len(parsed_defects))

    try:
        site_result = await session.execute(select(Site).where(Site.id == site_id))
        site = site_result.scalar_one_or_none()
        if site is None:
            raise NoResultFound(f"Site {site_id} not found")

        if inspection_id is not None:
            insp_result = await session.execute(
                select(Inspection).where(
                    Inspection.id == inspection_id, Inspection.site_id == site_id
                )
            )
            inspection = insp_result.scalar_one_or_none()
            if inspection is None:
                raise NoResultFound(
                    f"Inspection {inspection_id} not found on site {site_id}"
                )
            if inspection_type is not None:
                inspection.inspection_type = inspection_type.value
        else:
            new_kwargs = {}
            if inspection_type is not None:
                new_kwargs["inspection_type"] = inspection_type.value
            inspection = Inspection(
                site_id=site_id,
                inspection_date=datetime.now(timezone.utc),
                status=InspectionStatus.PROCESSING,
                **new_kwargs,
            )
            session.add(inspection)
            await session.flush()
            log.info("inspection_created", inspection_id=str(inspection.id))

        thermal_url: str | None = None
        rgb_url: str | None = None
        if terra.thermal_ortho_path is not None:
            key = f"sites/{site.id}/inspections/{inspection.id}/orthomosaic_thermal.tif"
            thermal_url = store.upload(terra.thermal_ortho_path, key)
            inspection.orthomosaic_thermal_url = thermal_url
            log.info("thermal_uploaded", url=thermal_url)
        if terra.rgb_ortho_path is not None:
            key = f"sites/{site.id}/inspections/{inspection.id}/orthomosaic_rgb.tif"
            rgb_url = store.upload(terra.rgb_ortho_path, key)
            inspection.orthomosaic_rgb_url = rgb_url
            log.info("rgb_uploaded", url=rgb_url)

        dt_result = await session.execute(
            select(DefectType).where(DefectType.vertical == VerticalType.SOLAR)
        )
        taxonomy = {dt.code: dt for dt in dt_result.scalars().all()}
        if not taxonomy:
            raise RuntimeError(
                "No solar defect_types seeded — run `alembic upgrade head` first."
            )

        assumptions = FinancialAssumptions.from_site_settings(site.settings)
        log.info(
            "financial_assumptions",
            module_loss_kw=assumptions.module_loss_kw,
            sun_hours=assumptions.sun_hours_per_day,
            kwh_price=assumptions.kwh_price_usd,
        )

        inserted = 0
        mapped = 0
        unmapped = 0
        skipped = 0
        total_power = 0.0
        total_usd = 0.0

        # First pass: keep only defects with a known type, and collect their
        # points for ONE batched spatial match (the per-defect matcher was a
        # 2-query-per-defect N+1 — ~56k round-trips at utility scale).
        valid: list[tuple[Any, str]] = []  # (parsed_defect, taxonomy code)
        for pd in parsed_defects:
            code = map_terra_type(pd.terra_type)
            if code is None or code not in taxonomy:
                log.warning("unknown_defect_type", terra_type=pd.terra_type)
                skipped += 1
                continue
            valid.append((pd, code))

        asset_ids = await match_defects_to_assets_batch(
            session, site.id, [(pd.latitude, pd.longitude) for (pd, _c) in valid]
        )

        for (pd, code), asset_id in zip(valid, asset_ids):
            if asset_id is not None:
                mapped += 1
            else:
                unmapped += 1

            power_kw, annual_usd = compute_loss(pd.affected_modules, assumptions)
            total_power += power_kw
            total_usd += annual_usd

            session.add(
                Defect(
                    inspection_id=inspection.id,
                    asset_id=asset_id,
                    defect_type_id=taxonomy[code].id,
                    severity=pd.severity,
                    status=DefectStatus.NEW,
                    location=f"SRID=4326;POINT({pd.longitude} {pd.latitude})",
                    delta_temp_c=pd.delta_temp_c,
                    affected_module_count=pd.affected_modules,
                    thermal_image_url=pd.thermal_image_url,
                    rgb_image_url=pd.rgb_image_url,
                    estimated_power_loss_kw=power_kw,
                    estimated_annual_loss_usd=annual_usd,
                    confidence=pd.confidence,
                )
            )
            inserted += 1

        inspection.status = InspectionStatus.PROCESSED
        inspection.processing_log = {
            "ingested_at": datetime.now(timezone.utc).isoformat(),
            "parsed": len(parsed_defects),
            "inserted": inserted,
            "mapped": mapped,
            "unmapped": unmapped,
            "skipped_unknown_type": skipped,
            "total_estimated_power_loss_kw": round(total_power, 3),
            "total_estimated_annual_loss_usd": round(total_usd, 2),
            "thermal_url": thermal_url,
            "rgb_url": rgb_url,
        }

        await session.commit()
        log.info(
            "ingestion_completed",
            inspection_id=str(inspection.id),
            parsed=len(parsed_defects),
            inserted=inserted,
            mapped=mapped,
            unmapped=unmapped,
            skipped=skipped,
        )

        return IngestionResult(
            inspection_id=inspection.id,
            parsed=len(parsed_defects),
            inserted=inserted,
            mapped=mapped,
            unmapped=unmapped,
            skipped=skipped,
            thermal_url=thermal_url,
            rgb_url=rgb_url,
            estimated_power_loss_kw=round(total_power, 3),
            estimated_annual_loss_usd=round(total_usd, 2),
        )

    except Exception:
        await session.rollback()
        raise
