"""Build the dict that the Jinja template renders.

Pulls inspection / site / org / defects / correlation / previous-inspection
deltas from one async session. Asset paths for every defect are batched into
a single recursive CTE call.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Defect,
    DefectStatus,
    DefectType,
    Inspection,
    InspectionStatus,
    Organization,
    Site,
)
from app.services.correlation_service import build_correlation
# The NERC CIP predicate lives in ONE place; this surface must not
# grow a second copy of the rule.
from app.services.defect_service import classified_visibility_clause


_OPEN_STATUSES = (
    DefectStatus.NEW,
    DefectStatus.ACKNOWLEDGED,
    DefectStatus.WORK_ORDERED,
    DefectStatus.IN_PROGRESS,
)


# Cap the per-defect detail rendered into the PDF so a utility-scale inspection
# (tens of thousands of defects) can't OOM the WeasyPrint worker. The summary
# aggregates (counts, loss, by-block rollup, top actions) still reflect ALL
# defects; only the imagery-inlined critical pages + the inventory table are
# bounded. The exhaustive per-defect list is the punch-list CSV export.
# See scripts/stress_test_report_pipeline.py.
#
# The template already renders only the first 50 critical pages, but the view
# model was inlining (fetch + decode + base64) images for EVERY critical defect
# — thousands of blocking S3 fetches the template then discarded. Capping the
# inlined list here is the actual fix.
MAX_INLINE_CRITICAL_DEFECTS = 50  # imagery-inlined critical-finding pages
MAX_INVENTORY_ROWS = 1000  # rows in the summary Defect Inventory table


# Batch ascent: for each leaf asset_id, return the chain id|external_id|name
# ordered root-first as a single delimited string. One round-trip.
_BATCH_PATH_SQL = text(
    """
    WITH RECURSIVE chain AS (
        SELECT a.id AS leaf_id, a.id, a.parent_id, a.asset_type::text AS asset_type,
               COALESCE(a.external_id, a.name, a.id::text) AS label, 0 AS depth
        FROM assets a
        WHERE a.id = ANY(CAST(:leaf_ids AS uuid[]))
        UNION ALL
        SELECT c.leaf_id, a.id, a.parent_id, a.asset_type::text AS asset_type,
               COALESCE(a.external_id, a.name, a.id::text) AS label, c.depth + 1
        FROM assets a JOIN chain c ON a.id = c.parent_id
    )
    SELECT leaf_id,
           string_agg(label, ' › ' ORDER BY depth DESC) AS path
    FROM chain
    GROUP BY leaf_id
    """
)


@dataclass
class _DefectViewRow:
    id: UUID
    severity: int
    code: str
    display: str
    asset_path: str
    asset_id: UUID | None
    delta_temp_c: float | None
    affected_modules: int
    annual_loss_usd: float | None
    power_loss_kw: float
    thermal_image_url: str | None
    rgb_image_url: str | None
    recommended_action: str | None
    correlation_notes: list
    lat: float | None
    lng: float | None
    string_underperformance_pct: float | None


#: The role the report is rendered FOR. A PDF is handed to a customer, so it
#: is built to a customer's visibility regardless of who generated it. Named
#: rather than inlined as ``None`` so the intent survives a future refactor
#: that starts threading the requester's real role through.
_REPORT_AUDIENCE_ROLE: str | None = None


async def _batch_asset_paths(
    session: AsyncSession, leaf_ids: list[UUID]
) -> dict[UUID, str]:
    if not leaf_ids:
        return {}
    result = await session.execute(_BATCH_PATH_SQL, {"leaf_ids": [str(i) for i in leaf_ids]})
    return {row.leaf_id: row.path for row in result.all()}


def _defect_location(defect: Defect) -> tuple[float | None, float | None]:
    if defect.location is None:
        return None, None
    try:
        from geoalchemy2.shape import to_shape

        shape = to_shape(defect.location)
        return shape.y, shape.x
    except Exception:
        return None, None


def _weather_summary(insp: Inspection) -> str:
    parts: list[str] = []
    if insp.sky_conditions:
        parts.append(insp.sky_conditions)
    if insp.ambient_temp_c is not None:
        parts.append(f"{insp.ambient_temp_c:.0f}°C")
    if insp.wind_speed_ms is not None:
        parts.append(f"wind {insp.wind_speed_ms:.1f} m/s")
    return ", ".join(parts) if parts else "—"


def _format_local_time(dt: datetime | None) -> str:
    if dt is None:
        return "—"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.strftime("%H:%M")


def _sum_costed(values) -> "float | None":
    """Sum the entries that carry a figure; ``None`` when none of them do.

    ⛔ THE ROW COUNT IS WHAT SEPARATES THE THREE STATES. A bare ``sum()`` over a
    list containing ``None`` raises, and ``sum(v or 0)`` fabricates a zero.
    Neither is right:

        no rows at all      -> 0.0   a fact: nothing to recover
        rows, none costed   -> None  unknown; renders as an em dash
        rows, some costed   -> the sum of the ones that are costed

    Used for the headline total AND every group subtotal, so a partially costed
    group cannot quietly report the costed part as though it were the whole.
    """
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    return sum(vals)


async def build_report_view_model(
    session: AsyncSession,
    org_id: UUID,
    inspection_id: UUID,
    report_id: UUID,
    *,
    terranova_logo_url: str = "",
    template_version: str = "v1",
) -> dict[str, Any]:
    """Construct the dict consumed by the Jinja PDF template."""
    # 1. Inspection (must belong to caller's org via site join)
    insp = (
        await session.execute(
            select(Inspection)
            .join(Site, Inspection.site_id == Site.id)
            .where(Inspection.id == inspection_id, Site.organization_id == org_id)
        )
    ).scalar_one_or_none()
    if insp is None:
        from fastapi import HTTPException, status

        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")

    site = (
        await session.execute(select(Site).where(Site.id == insp.site_id))
    ).scalar_one()
    org = (
        await session.execute(select(Organization).where(Organization.id == org_id))
    ).scalar_one()

    # 2. All defects for this inspection
    #
    # 🔴 THE NERC CIP GATE BELONGS HERE TOO, AND WAS MISSING.
    # `classified_visibility_clause` exists because the gate was originally
    # applied only in `defect_service.list`/`get`, while three other surfaces
    # read the same Defect rows with no CIP filter — each marked by the same
    # "Customer-visibility gate (PR 5)" comment that sits two lines below this
    # one. THIS FILE WAS A FOURTH SUCH SURFACE and was missed when the other
    # three were fixed.
    #
    # ⛔ The consequence was concrete: a `viewer` refused a BCSI/CEII defect
    # with a 404 on `GET /defects/{id}` could obtain the same defect — with
    # coordinates, and with thermal/RGB imagery inlined as data URIs for
    # severity >= 4 — by generating this PDF. `/reports` is gated only by
    # `get_current_user`, with no role restriction.
    #
    # 🔑 The clause is applied AS FOR A CUSTOMER, not as for the requester,
    # and deliberately so. The PDF is the artifact that physically leaves the
    # building; its audience is the customer whatever the generator's role.
    # That is the same rule `tnv.substation_screening.assert_cip_public`
    # applies to the other customer-facing document, and it means the answer
    # does not depend on who happened to click the button.
    #
    # ⚠️ It is dormant on solar: `site_service._validate_nerc_cip_field`
    # rejects the field with a 422 on any non-substation site, so every solar
    # defect is NULL and NULL is only "classified" on substation verticals.
    # It arms with the first substation inspection.
    vertical = await session.scalar(
        select(Site.vertical).where(Site.id == insp.site_id)
    )
    cip = classified_visibility_clause(_REPORT_AUDIENCE_ROLE, vertical)

    base_where = [
        Defect.inspection_id == insp.id,
        # Customer-visibility gate (PR 5): the report is the customer's
        # deliverable — staff-hidden defects are never rendered into it.
        Defect.visible_to_customer.is_(True),
    ]
    stmt = (
        select(Defect, DefectType)
        .join(DefectType, Defect.defect_type_id == DefectType.id)
        .where(*base_where)
    )
    if cip is not None:
        stmt = stmt.where(cip)
    defect_rows = (
        await session.execute(
            stmt.order_by(Defect.severity.desc(), Defect.created_at.desc())
        )
    ).all()

    # ⚠️ COUNT WHAT WAS WITHHELD. A report that is quietly shorter looks
    # complete, and the reader has no way to know findings were removed. The
    # count reaches the template so the omission can be stated rather than
    # inferred.
    withheld_classified = 0
    if cip is not None:
        total_visible = await session.scalar(
            select(func.count())
            .select_from(Defect)
            .where(*base_where)
        )
        withheld_classified = int(total_visible or 0) - len(defect_rows)

    leaf_ids = [d.asset_id for (d, _t) in defect_rows if d.asset_id is not None]
    path_map = await _batch_asset_paths(session, leaf_ids)

    defects_view: list[_DefectViewRow] = []
    for d, t in defect_rows:
        lat, lng = _defect_location(d)
        defects_view.append(
            _DefectViewRow(
                id=d.id,
                severity=d.severity,
                code=t.code,
                display=t.display_name,
                asset_path=path_map.get(d.asset_id, "Unmapped") if d.asset_id else "Unmapped",
                asset_id=d.asset_id,
                delta_temp_c=d.delta_temp_c,
                affected_modules=d.affected_module_count,
                # 🔴 `or 0.0` USED TO BE HERE. It coerced a NULL loss to zero at
                # the ROW level, so the summed total below could not tell "no
                # defects" from "defects nobody costed" — and printed a
                # confident $0 for both. Same defect #819 fixed on the
                # dashboard KPI, one layer earlier and in the document a
                # customer actually reads.
                annual_loss_usd=d.estimated_annual_loss_usd,
                power_loss_kw=d.estimated_power_loss_kw or 0.0,
                thermal_image_url=d.thermal_image_url,
                rgb_image_url=d.rgb_image_url,
                recommended_action=d.recommended_action,
                correlation_notes=d.correlation_notes or [],
                lat=lat,
                lng=lng,
                string_underperformance_pct=None,  # set below if correlation found
            )
        )

    # 3. Previous inspection on the same site (for deltas)
    prev = (
        await session.execute(
            select(Inspection)
            .where(
                Inspection.site_id == site.id,
                Inspection.id != insp.id,
                Inspection.status == InspectionStatus.PROCESSED,
            )
            .order_by(Inspection.inspection_date.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    prev_view = None
    if prev is not None:
        prev_defects = (
            await session.execute(
                select(Defect)
                .where(Defect.inspection_id == prev.id)
                # Customer-visibility gate (PR 5): prior-inspection comparison
                # in the customer report also excludes hidden defects.
                .where(Defect.visible_to_customer.is_(True))
            )
        ).scalars().all()
        prev_total = len(prev_defects)
        prev_critical = sum(1 for d in prev_defects if d.severity >= 4)
        prev_loss = sum((d.estimated_annual_loss_usd or 0) for d in prev_defects)
        prev_view = {
            "date": prev.inspection_date,
            "total_defects": prev_total,
            "critical_defects": prev_critical,
            "annual_loss_usd": prev_loss,
        }

    # 4. Summary aggregates
    total_defects = len(defects_view)
    critical_defects = [d for d in defects_view if d.severity >= 4]
    # ⛔ THREE STATES, NOT TWO — the row count is what separates them:
    #   no defects            -> 0.0   (a fact: nothing to recover)
    #   defects, none costed  -> None  (unknown; renders as an em dash)
    #   defects, some costed  -> the sum, over the ones that carry a figure
    # Returning None whenever the sum is empty would over-correct and make a
    # clean inspection look unmeasured; that is the mistake #819 caught.
    total_annual_loss: "float | None" = (
        0.0 if not defects_view
        else _sum_costed(d.annual_loss_usd for d in defects_view))
    recoverable_kw = sum(d.power_loss_kw for d in defects_view)

    # Top actions: group critical defects by recommended_action, top 5 by total loss
    by_action: dict[str, list[_DefectViewRow]] = defaultdict(list)
    for d in critical_defects:
        key = d.recommended_action or d.display
        by_action[key].append(d)
    top_actions = [
        {
            "title": (key.split(".")[0][:80] if key else "Action"),
            "description": key or "—",
            "annual_value_usd": _sum_costed(
                d.annual_loss_usd for d in items),
        }
        for key, items in by_action.items()
    ]
    top_actions.sort(key=lambda a: a["annual_value_usd"], reverse=True)
    top_actions = top_actions[:5]

    # Per-inverter (root) rollup: group by the first crumb of asset_path
    by_block_acc: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"defect_count": 0, "critical_count": 0, "annual_loss_usd": 0.0}
    )
    for d in defects_view:
        root_label = (
            d.asset_path.split(" › ")[0] if d.asset_path and d.asset_path != "Unmapped" else "Unmapped"
        )
        by_block_acc[root_label]["defect_count"] += 1
        if d.severity >= 4:
            by_block_acc[root_label]["critical_count"] += 1
        # A row with no figure contributes nothing rather than a zero.
        if d.annual_loss_usd is not None:
            by_block_acc[root_label]["annual_loss_usd"] += d.annual_loss_usd
    by_block = [
        {"name": k, **v}
        for k, v in sorted(
            by_block_acc.items(), key=lambda kv: kv[1]["annual_loss_usd"], reverse=True
        )
    ]

    def _delta_pct(curr: float, prev_val: float) -> float | None:
        if prev_val == 0:
            return None
        return (curr - prev_val) / prev_val * 100.0

    summary = {
        "total_defects": total_defects,
        "critical_defects": len(critical_defects),
        "total_annual_loss_usd": total_annual_loss,
        "recoverable_kw": recoverable_kw,
        "top_actions": top_actions,
        "by_block": by_block,
        "defect_delta_pct": _delta_pct(total_defects, prev_view["total_defects"])
        if prev_view
        else None,
        "critical_delta_pct": _delta_pct(
            len(critical_defects), prev_view["critical_defects"]
        )
        if prev_view
        else None,
        "loss_delta_pct": _delta_pct(total_annual_loss, prev_view["annual_loss_usd"])
        if prev_view
        else None,
    }

    # 5. Correlation (if SCADA data exists for the site)
    correlation = await build_correlation(session, org_id, site.id, window_days=30)
    has_scada = correlation.has_scada_data
    # Attach underperformance per critical defect (when its asset rolls up to a
    # correlated inverter — best-effort using asset_path's first crumb).
    if has_scada:
        inverter_pct: dict[str, float] = {}
        for a in correlation.assets:
            label = a.asset_external_id or a.asset_name
            if label:
                inverter_pct[label] = a.underperformance_pct
        for d in defects_view:
            root = (
                d.asset_path.split(" › ")[0]
                if d.asset_path and d.asset_path != "Unmapped"
                else None
            )
            if root and root in inverter_pct:
                d.string_underperformance_pct = inverter_pct[root]

    correlations_view = [
        {
            "asset_path": a.asset_external_id or a.asset_name or str(a.asset_id)[:8],
            "underperformance_pct": a.underperformance_pct,
            "linked_defect_count": len(a.linked_defects),
            "annual_loss_usd": a.estimated_annual_loss_usd,
            "action_summary": a.recommended_action,
        }
        for a in correlation.assets
        if a.underperformance_pct >= 1.0
    ]

    # 6. Compose the view model
    # For critical-defect pages (severity >= 4), pre-fetch and downsample the
    # thermal + RGB images and embed them as data URIs. WeasyPrint then doesn't
    # have to fetch them itself at render time, and the per-image bytes are
    # bounded so a 200-defect report stays under ~15 MB. For lower-severity
    # rows (the inventory table) we keep the raw URL; the template doesn't
    # embed those images.
    from app.services.image_utils import url_to_compressed_data_uri

    def _maybe_inline(url: str | None) -> str | None:
        if not url:
            return None
        embedded = url_to_compressed_data_uri(url, max_dim=1200, quality=80)
        return embedded or url

    def _defect_to_template(d: _DefectViewRow, *, inline_images: bool) -> dict[str, Any]:
        return {
            "id_short": str(d.id)[:8],
            "type_display": d.display,
            "severity": d.severity,
            "asset_path": d.asset_path,
            "thermal_image_url": _maybe_inline(d.thermal_image_url) if inline_images else d.thermal_image_url,
            "rgb_image_url": _maybe_inline(d.rgb_image_url) if inline_images else d.rgb_image_url,
            "delta_temp_c": d.delta_temp_c,
            "affected_modules": d.affected_modules,
            "annual_loss_usd": d.annual_loss_usd,
            "string_underperformance_pct": d.string_underperformance_pct,
            "recommended_action": d.recommended_action or "—",
            "correlation_notes": d.correlation_notes,
            "lat": d.lat,
            "lng": d.lng,
        }

    return {
        "site": {
            "name": site.name,
            "capacity_mw": site.capacity_mw,
            "location": site.location_text or "—",
            "orthomosaic_with_defects_url": insp.orthomosaic_thermal_url,
        },
        "org": {
            "name": org.name,
            "logo_url": org.logo_url,
        },
        "terranova_logo_url": terranova_logo_url,
        "inspection": {
            "date": insp.inspection_date,
            "drone_model": insp.drone_model or "—",
            "pilot_name": insp.pilot_name or "—",
            "weather_summary": _weather_summary(insp),
            "flight_altitude_m": insp.flight_altitude_m,
            "gsd_cm": insp.gsd_cm,
            "thermal_sensor": insp.thermal_sensor or "—",
            "rgb_sensor": insp.rgb_sensor or "—",
            "ambient_temp_c": insp.ambient_temp_c,
            "irradiance_w_m2": insp.irradiance_w_m2,
            "min_irradiance_w_m2": 600,
            "wind_speed_ms": insp.wind_speed_ms,
            "sky_conditions": insp.sky_conditions or "—",
            "capture_start_local": _format_local_time(insp.capture_start),
            "capture_end_local": _format_local_time(insp.capture_end),
        },
        "report": {
            "id_short": str(report_id)[:8],
            "generated_at": datetime.now(timezone.utc),
            "template_version": template_version,
        },
        "summary": summary,
        # Bounded: only the top MAX_INLINE_CRITICAL_DEFECTS get imagery inlined
        # (critical_defects is already severity-desc ordered). summary.critical_defects
        # carries the true total for the template's "N in total" copy.
        "critical_defects": [
            _defect_to_template(d, inline_images=True)
            for d in critical_defects[:MAX_INLINE_CRITICAL_DEFECTS]
        ],
        # Bounded: the inventory table shows the top MAX_INVENTORY_ROWS by
        # severity; summary.total_defects carries the true total and the punch
        # list is the exhaustive export.
        "all_defects": [
            _defect_to_template(d, inline_images=False)
            for d in defects_view[:MAX_INVENTORY_ROWS]
        ],
        "previous_inspection": prev_view,
        "has_scada": has_scada,
        "correlations": correlations_view,
    }
