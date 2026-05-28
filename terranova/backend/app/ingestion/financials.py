"""Estimated power loss and annual revenue impact per defect.

Defaults follow the prompt: 0.5 kW per affected module, 4.5 sun hours/day,
$0.05/kWh. Sites override via `Site.settings` JSONB keys: `module_loss_kw`,
`sun_hours_per_day`, `kwh_price_usd`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FinancialAssumptions:
    module_loss_kw: float = 0.5
    sun_hours_per_day: float = 4.5
    kwh_price_usd: float = 0.05

    @classmethod
    def from_site_settings(cls, settings: dict[str, Any] | None) -> "FinancialAssumptions":
        s = settings or {}
        return cls(
            module_loss_kw=float(s.get("module_loss_kw", 0.5)),
            sun_hours_per_day=float(s.get("sun_hours_per_day", 4.5)),
            kwh_price_usd=float(s.get("kwh_price_usd", 0.05)),
        )


def compute_loss(
    affected_modules: int, assumptions: FinancialAssumptions
) -> tuple[float, float]:
    """Return (estimated_power_loss_kw, estimated_annual_loss_usd)."""
    n = max(0, affected_modules)
    power_kw = n * assumptions.module_loss_kw
    annual_kwh = power_kw * assumptions.sun_hours_per_day * 365
    annual_usd = annual_kwh * assumptions.kwh_price_usd
    return round(power_kw, 4), round(annual_usd, 2)
