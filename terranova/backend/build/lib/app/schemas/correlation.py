"""Schemas for SCADA upload + correlation analysis."""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from app.core.object_urls import OptionalSignedObjectUrl


class InverterDataIngestResult(BaseModel):
    site_id: UUID
    rows_parsed: int
    rows_inserted: int
    rows_skipped_unknown_asset: int
    rows_skipped_invalid: int
    unique_assets: int
    skipped_asset_ids: list[str]  # external_ids the parser couldn't match


class CorrelationDefectRef(BaseModel):
    defect_id: UUID
    severity: int
    defect_code: str
    affected_modules: int
    estimated_annual_loss_usd: float | None
    thermal_image_url: OptionalSignedObjectUrl


class ProductionPoint(BaseModel):
    timestamp: datetime
    kw_output: float
    expected_kw: float | None


class AssetCorrelation(BaseModel):
    """Correlation findings for one inverter (or string) at this site."""
    asset_id: UUID
    asset_type: str
    asset_external_id: str | None
    asset_name: str | None

    # 30-day aggregates
    days_observed: int
    avg_kw_output: float
    avg_expected_kw: float | None
    underperformance_pct: float
    underperformance_kw: float

    # Defects rolled up under this asset
    linked_defects: list[CorrelationDefectRef]

    # Sparkline series (daily average actual vs expected)
    daily_series: list[ProductionPoint]

    # Output of correlation_rules.evaluate()
    finding_priority: int  # 1..5
    finding_confidence: str  # "high" | "medium" | "low"
    finding_summary: str
    recommended_action: str
    estimated_annual_loss_usd: float
    estimated_recovery_kw: float
    truck_roll_justified: bool
    payback_months_estimate: int | None
    notes: list[str]


class SiteCorrelation(BaseModel):
    site_id: UUID
    window_days: int
    assets: list[AssetCorrelation]
    has_scada_data: bool
