"""Per-site YoY trend response schemas.

Surfaces the operator-side YoY arc (#89-91 + #93) to the customer
Next.js frontend. The shape mirrors what the operator PDF panel
shows: chronological per-inspection metrics + latest-vs-previous
delta. See `docs/scoping/solar-substation-feature-stocktake-2026-06-24.md`
G5 for the strategic framing.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class YoYInspectionPoint(BaseModel):
    """One processed inspection's aggregate metrics."""
    inspection_id: UUID
    inspection_date: datetime
    defect_count: int
    critical_count: int
    estimated_annual_loss_usd: float
    severity_mix: dict[int, int]
    # True for a post-commissioning inspection — the site's acceptance baseline
    # (IEC 62446-1). The YoY series is chronological, so this is naturally the
    # first point; the flag lets the frontend label it explicitly.
    is_baseline: bool = False


class YoYDelta(BaseModel):
    """Latest vs previous inspection delta. None when <2 inspections."""
    defect_count_change: int
    defect_count_pct_change: float | None
    estimated_annual_loss_change_usd: float
    estimated_annual_loss_pct_change: float | None
    critical_count_change: int


class SiteYoY(BaseModel):
    """Trend data for a single site: chronological points + latest delta."""
    site_id: UUID
    site_name: str
    inspections: list[YoYInspectionPoint]
    delta: YoYDelta | None
