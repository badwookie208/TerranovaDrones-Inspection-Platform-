"""Dashboard response schemas.

One endpoint (`GET /api/v1/dashboard/portfolio`) returns the entire payload so
the home page can render with one fetch.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class SiteAttention(BaseModel):
    site_id: UUID
    site_name: str
    capacity_mw: float | None
    new_defects_since: int
    open_critical_count: int
    #: ⛔ NULLABLE, AND THE THREE STATES ARE DISTINCT.
    #: `0.0` — no open defects; there is genuinely nothing to recover.
    #: `None` — open defects exist and NONE of them carries a cost estimate.
    #: a number — the sum of what IS costed.
    #: A `coalesce(..., 0.0)` collapsed the middle case into the first, and
    #: the UI then rendered "$0" for a site with twelve open criticals.
    estimated_annual_loss_usd: float | None
    last_inspection_date: datetime | None


ActivityKind = Literal[
    "inspection_completed",
    "critical_defect_detected",
    "report_generated",
]


class ActivityItem(BaseModel):
    kind: ActivityKind
    timestamp: datetime
    site_id: UUID
    site_name: str
    target_id: UUID
    description: str


class AcceptanceSummary(BaseModel):
    """Commissioning (IEC 62446-1) acceptance rollup across the portfolio. The
    frontend hides the KPI when `total == 0` (no commissioning flights)."""
    total: int
    passed: int
    conditional: int
    failed: int


class PortfolioDashboard(BaseModel):
    total_sites: int

    #: 🔴 NULLABLE ON PURPOSE. `None` means "no open defect carries a loss
    #: estimate", which is NOT the same as `0.0` ("there is nothing to
    #: recover"). This was `float` with a `coalesce(..., 0.0)` behind it, so a
    #: customer whose findings have no financials — every screening-sourced
    #: finding, by construction — saw a confident "$0".
    #:
    #: A renderer MUST show `None` as "—" or "not estimated", never as a
    #: currency value. `open_defect_count` and `loss_estimate_defect_count`
    #: exist so it can say WHY.
    total_annual_loss_usd: float | None

    #: Open, customer-visible defects that carry a loss estimate, and the total
    #: open count. When these differ, the loss figure covers only part of the
    #: portfolio and the card must say so rather than implying completeness.
    loss_estimate_defect_count: int = 0
    open_defect_count: int = 0

    open_critical_defects: int
    inspections_last_30_days: int
    needs_attention: list[SiteAttention]
    recent_activity: list[ActivityItem]
    acceptance: AcceptanceSummary
    since: datetime
