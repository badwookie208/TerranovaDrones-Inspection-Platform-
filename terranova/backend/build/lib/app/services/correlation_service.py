"""Correlate SCADA production data with drone-detected defects per asset.

Pipeline:
  1. Aggregate InverterReading rows by asset over the configured window (30d).
  2. Compute underperformance: (expected_avg - actual_avg) / expected_avg.
  3. Walk the asset tree to roll defects up under each top-level inverter.
  4. Call correlation_rules.evaluate() to get the human finding + dollar math.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import (
    Asset,
    AssetType,
    Defect,
    DefectStatus,
    DefectType,
    Inspection,
    InverterReading,
    Site,
)
from app.schemas.correlation import (
    AssetCorrelation,
    CorrelationDefectRef,
    InverterDataIngestResult,
    ProductionPoint,
    SiteCorrelation,
)
from app.services.correlation_rules import (
    CorrelationInput,
    Severity,
    evaluate,
)
from app.services.scada_parser import ParsedReading, parse_scada_csv


_OPEN_STATUSES = (
    DefectStatus.NEW,
    DefectStatus.ACKNOWLEDGED,
    DefectStatus.WORK_ORDERED,
    DefectStatus.IN_PROGRESS,
)

# Widespread-vs-localized cutoffs for the adjacent_strings_normal signal.
# Calibrated against a typical 12-30 string inverter topology where a single
# string outage is ~0.2-4% of inverter modules and a combiner outage is
# ~5-13%. 5% is the smallest fraction that cannot be explained by a single
# string; 20% strings-touched catches PID/soiling fronts that spread thinly
# across many strings without yet hitting the 5% module bar.
# IEC TS 62446-3 and IEA PVPS T13-10 classify scope categorically
# (module/string/multi-string) without publishing inverter-coverage cutoffs,
# so this is an engineering derivation rather than a standards value.
# Overridable per-org via org.settings.correlation_widespread_module_pct
# and correlation_widespread_strings_pct.
_DEFAULT_WIDESPREAD_MODULE_PCT = 0.05
_DEFAULT_WIDESPREAD_STRINGS_PCT = 0.20

_log = get_logger("correlation")


# ---------- Ingest ----------


async def ingest_inverter_csv(
    session: AsyncSession,
    org_id: UUID,
    site_id: UUID,
    csv_content: str | bytes,
    source: str | None = None,
) -> InverterDataIngestResult:
    site = await _load_site(session, org_id, site_id)

    parsed = parse_scada_csv(csv_content)

    # Build asset_ref → Asset map for this site (match external_id or name)
    result = await session.execute(
        select(Asset).where(
            Asset.site_id == site.id,
            Asset.asset_type.in_(
                (AssetType.INVERTER, AssetType.STRING, AssetType.COMBINER)
            ),
        )
    )
    assets = result.scalars().all()
    by_external = {a.external_id: a for a in assets if a.external_id}
    by_name = {a.name: a for a in assets if a.name}

    inserted = 0
    skipped_asset = 0
    skipped_invalid = 0
    skipped_refs: set[str] = set()
    seen_assets: set[UUID] = set()

    for r in parsed:
        if r.kw_output is None or r.kw_output < 0:
            skipped_invalid += 1
            continue
        asset = by_external.get(r.asset_ref) or by_name.get(r.asset_ref)
        if asset is None:
            skipped_asset += 1
            skipped_refs.add(r.asset_ref)
            continue

        session.add(
            InverterReading(
                asset_id=asset.id,
                timestamp=r.timestamp,
                kw_output=r.kw_output,
                expected_kw=r.expected_kw,
                irradiance_w_m2=r.irradiance_w_m2,
                ambient_temp_c=r.ambient_temp_c,
                source=source,
            )
        )
        inserted += 1
        seen_assets.add(asset.id)

    await session.commit()
    return InverterDataIngestResult(
        site_id=site.id,
        rows_parsed=len(parsed),
        rows_inserted=inserted,
        rows_skipped_unknown_asset=skipped_asset,
        rows_skipped_invalid=skipped_invalid,
        unique_assets=len(seen_assets),
        skipped_asset_ids=sorted(skipped_refs)[:50],
    )


# ---------- Correlate ----------


# Recursive descent: given an inverter asset id, return all descendant module ids.
_DESCENDANTS_SQL = text(
    """
    WITH RECURSIVE descendants AS (
        SELECT id, parent_id, asset_type FROM assets WHERE parent_id = :root_id
        UNION ALL
        SELECT a.id, a.parent_id, a.asset_type
        FROM assets a JOIN descendants d ON a.parent_id = d.id
    )
    SELECT id, parent_id, asset_type::text AS asset_type FROM descendants
    """
)


from sqlalchemy import true

from app.services.defect_service import classified_visibility_clause


def _cip_clause(user_role, vertical):
    """Shared CIP predicate, or an always-true clause for bypassing roles."""
    clause = classified_visibility_clause(user_role, vertical)
    return true() if clause is None else clause


async def build_correlation(
    session: AsyncSession,
    org_id: UUID,
    site_id: UUID,
    window_days: int = 30,
    user_role: str | None = None,
) -> SiteCorrelation:
    site = await _load_site(session, org_id, site_id)
    settings = site.settings or {}
    sun_hours = float(settings.get("sun_hours_per_day", 5.0))
    kwh_price = float(settings.get("kwh_price_usd", 0.05))
    module_wp = float(settings.get("module_wp", site.module_wp or 400))

    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)

    # Inverter assets for this site
    inv_result = await session.execute(
        select(Asset).where(
            Asset.site_id == site.id,
            Asset.asset_type == AssetType.INVERTER,
        )
    )
    inverters = inv_result.scalars().all()

    # Check whether any SCADA data exists for the site at all
    any_scada = (
        await session.execute(
            select(InverterReading.id)
            .join(Asset, Asset.id == InverterReading.asset_id)
            .where(Asset.site_id == site.id)
            .limit(1)
        )
    ).scalar_one_or_none()

    out: list[AssetCorrelation] = []

    for inv in inverters:
        # Aggregate readings for this inverter within the window
        readings_q = (
            select(InverterReading)
            .where(
                InverterReading.asset_id == inv.id,
                InverterReading.timestamp >= cutoff,
            )
            .order_by(InverterReading.timestamp.asc())
        )
        readings = (await session.execute(readings_q)).scalars().all()
        if not readings:
            continue

        kw_values = [r.kw_output for r in readings if r.kw_output is not None]
        expected_values = [r.expected_kw for r in readings if r.expected_kw is not None]

        if not kw_values:
            continue

        avg_kw = sum(kw_values) / len(kw_values)
        avg_expected = (
            sum(expected_values) / len(expected_values) if expected_values else None
        )

        if avg_expected and avg_expected > 0:
            underperf_pct = max(0.0, (avg_expected - avg_kw) / avg_expected * 100.0)
        else:
            # Fall back: compare to capacity_kw if present, else 0%
            cap = float((inv.metadata_json or {}).get("capacity_kw", 0))
            underperf_pct = max(0.0, (cap - avg_kw) / cap * 100.0) if cap > 0 else 0.0
            avg_expected = cap if cap > 0 else None

        underperf_kw = (
            max(0.0, (avg_expected or 0) - avg_kw) if avg_expected else 0.0
        )
        days_observed = max(
            1,
            (readings[-1].timestamp - readings[0].timestamp).days,
        )

        # Daily averages for the sparkline
        daily_buckets: dict[str, list[InverterReading]] = {}
        for r in readings:
            day_key = r.timestamp.date().isoformat()
            daily_buckets.setdefault(day_key, []).append(r)
        daily_series = [
            ProductionPoint(
                timestamp=datetime.fromisoformat(k).replace(tzinfo=timezone.utc),
                kw_output=sum(x.kw_output for x in v) / len(v),
                expected_kw=(
                    sum(x.expected_kw for x in v if x.expected_kw is not None)
                    / max(1, len([x for x in v if x.expected_kw is not None]))
                    if any(x.expected_kw is not None for x in v)
                    else None
                ),
            )
            for k, v in sorted(daily_buckets.items())
        ]

        # Defects under this inverter (descendants via recursive CTE)
        desc_rows = (
            await session.execute(_DESCENDANTS_SQL, {"root_id": str(inv.id)})
        ).all()
        descendant_ids = [r.id for r in desc_rows]
        # Module-typed and string-typed descendants — denominators for the
        # adjacent-strings-normal heuristic. Also pre-build the
        # id → (asset_type, parent_id) map so we can attribute each defect's
        # asset to its string ancestor in O(1).
        descendant_module_ids = [
            r.id for r in desc_rows if r.asset_type == AssetType.MODULE.value
        ]
        descendant_string_ids = [
            r.id for r in desc_rows if r.asset_type == AssetType.STRING.value
        ]
        asset_type_by_id = {r.id: r.asset_type for r in desc_rows}
        parent_by_id = {r.id: r.parent_id for r in desc_rows}

        defects = []
        if descendant_ids:
            defect_q = (
                select(Defect, DefectType.code)
                .join(DefectType, Defect.defect_type_id == DefectType.id)
                .where(
                    Defect.asset_id.in_(descendant_ids),
                    Defect.status.in_(_OPEN_STATUSES),
                    # Customer-visibility gate (PR 5): the correlation view is
                    # customer-facing — staff-hidden defects are excluded.
                    Defect.visible_to_customer.is_(True),
                    # NERC CIP gate: this view returns defect id, severity, code
                    # and thermal_image_url — ungated, it handed classified
                    # substation findings to viewers and field techs.
                    _cip_clause(user_role, site.vertical),
                )
            )
            defect_rows = (await session.execute(defect_q)).all()
            defects = [(d, code) for (d, code) in defect_rows]

        linked = [
            CorrelationDefectRef(
                defect_id=d.id,
                severity=d.severity,
                defect_code=code,
                affected_modules=d.affected_module_count,
                estimated_annual_loss_usd=d.estimated_annual_loss_usd,
                thermal_image_url=d.thermal_image_url,
            )
            for (d, code) in defects
        ]

        defect_codes = [code for (_d, code) in defects]
        max_sev = max((d.severity for (d, _) in defects), default=1)
        affected_modules = sum(d.affected_module_count for (d, _) in defects) or 0

        # Adjacent-strings-normal heuristic.
        # Two-signal widespread classifier (see _DEFAULT_WIDESPREAD_* comments):
        #   - module coverage >= module_pct → widespread
        #   - distinct strings touched / total_strings >= strings_pct → widespread
        #   - any defect attached at combiner level or higher → widespread
        # Contiguity (strings_pct) catches PID/soiling that spreads thinly
        # across many strings without yet hitting the module-coverage bar.
        affected_string_ids: set[UUID] = set()
        has_supra_string_defect = False
        for d, _code in defects:
            atype = asset_type_by_id.get(d.asset_id)
            if atype == AssetType.MODULE.value:
                parent_id = parent_by_id.get(d.asset_id)
                if (
                    parent_id is not None
                    and asset_type_by_id.get(parent_id) == AssetType.STRING.value
                ):
                    affected_string_ids.add(parent_id)
            elif atype == AssetType.STRING.value:
                affected_string_ids.add(d.asset_id)
            elif atype is not None:
                # Combiner / inverter-level defect — widespread by definition.
                has_supra_string_defect = True

        total_modules = len(descendant_module_ids) or 1
        total_strings = len(descendant_string_ids) or 1
        module_coverage = affected_modules / total_modules
        strings_coverage = len(affected_string_ids) / total_strings
        module_pct_threshold = float(
            settings.get(
                "correlation_widespread_module_pct", _DEFAULT_WIDESPREAD_MODULE_PCT
            )
        )
        strings_pct_threshold = float(
            settings.get(
                "correlation_widespread_strings_pct", _DEFAULT_WIDESPREAD_STRINGS_PCT
            )
        )
        widespread = (
            has_supra_string_defect
            or module_coverage >= module_pct_threshold
            or strings_coverage >= strings_pct_threshold
        )
        adjacent_strings_normal = not widespread

        # Telemetry for offline calibration once real flights land. Logged at
        # info-level so it lands in the structured log stream alongside
        # request-correlated events.
        _log.info(
            "correlation.widespread_eval",
            asset_id=str(inv.id),
            asset_external_id=inv.external_id,
            affected_modules=affected_modules,
            total_modules=total_modules,
            module_coverage=round(module_coverage, 4),
            affected_strings=len(affected_string_ids),
            total_strings=total_strings,
            strings_coverage=round(strings_coverage, 4),
            has_supra_string_defect=has_supra_string_defect,
            widespread=widespread,
            module_pct_threshold=module_pct_threshold,
            strings_pct_threshold=strings_pct_threshold,
        )

        signal = CorrelationInput(
            defect_types=defect_codes if defect_codes else ["none_detected"],
            max_severity=Severity(max(1, min(5, max_sev))),
            affected_modules=affected_modules,
            string_underperformance_pct=underperf_pct,
            string_underperformance_duration_days=min(days_observed, window_days),
            adjacent_strings_normal=adjacent_strings_normal,
            weather_normalized=bool(expected_values),
        )
        finding = evaluate(
            signal,
            ctx={
                "module_wp": module_wp,
                "kwh_price_usd": kwh_price,
                "sun_hours_per_day": sun_hours,
                "module_replacement_cost_usd": float(
                    settings.get("module_replacement_cost_usd", 300)
                ),
                "truck_roll_cost_usd": float(
                    settings.get("truck_roll_cost_usd", 1200)
                ),
            },
        )

        # Total $/yr impact for this asset: combine rule estimate with defect-level rollup.
        annual_impact = finding.estimated_recovery_kw * sun_hours * 365 * kwh_price
        if annual_impact == 0:
            annual_impact = sum(
                (d.estimated_annual_loss_usd or 0) for (d, _) in defects
            )

        out.append(
            AssetCorrelation(
                asset_id=inv.id,
                asset_type=inv.asset_type.value if hasattr(inv.asset_type, "value") else inv.asset_type,
                asset_external_id=inv.external_id,
                asset_name=inv.name,
                days_observed=days_observed,
                avg_kw_output=round(avg_kw, 2),
                avg_expected_kw=round(avg_expected, 2) if avg_expected else None,
                underperformance_pct=round(underperf_pct, 2),
                underperformance_kw=round(underperf_kw, 2),
                linked_defects=linked,
                daily_series=daily_series,
                finding_priority=finding.priority,
                finding_confidence=finding.confidence,
                finding_summary=finding.finding_summary,
                recommended_action=finding.recommended_action,
                estimated_annual_loss_usd=round(annual_impact, 2),
                estimated_recovery_kw=round(finding.estimated_recovery_kw, 3),
                truck_roll_justified=finding.truck_roll_justified,
                payback_months_estimate=finding.payback_months_estimate,
                notes=finding.notes,
            )
        )

    # Sort by dollar impact desc
    out.sort(key=lambda a: a.estimated_annual_loss_usd, reverse=True)

    return SiteCorrelation(
        site_id=site.id,
        window_days=window_days,
        assets=out,
        has_scada_data=any_scada is not None,
    )


# ---------- helpers ----------


async def _load_site(session: AsyncSession, org_id: UUID, site_id: UUID) -> Site:
    from fastapi import HTTPException, status

    result = await session.execute(
        select(Site).where(Site.id == site_id, Site.organization_id == org_id)
    )
    site = result.scalar_one_or_none()
    if not site:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Site not found")
    return site
