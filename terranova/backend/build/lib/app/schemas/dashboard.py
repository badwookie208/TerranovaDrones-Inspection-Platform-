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
    estimated_annual_loss_usd: float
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
    total_annual_loss_usd: float
    open_critical_defects: int
    inspections_last_30_days: int
    needs_attention: list[SiteAttention]
    recent_activity: list[ActivityItem]
    acceptance: AcceptanceSummary
    since: datetime
