"""Pure-function financial math — no DB."""
import pytest

from app.ingestion.financials import FinancialAssumptions, compute_loss


def test_defaults_match_prompt_spec():
    a = FinancialAssumptions()
    assert a.module_loss_kw == 0.5
    assert a.sun_hours_per_day == 4.5
    assert a.kwh_price_usd == 0.05


def test_compute_loss_single_module_defaults():
    a = FinancialAssumptions()
    power_kw, annual_usd = compute_loss(1, a)
    # 0.5 kW × 4.5 h × 365 = 821.25 kWh × $0.05 = $41.0625
    assert power_kw == 0.5
    assert annual_usd == 41.06


def test_compute_loss_scales_linearly():
    a = FinancialAssumptions()
    p1, u1 = compute_loss(1, a)
    p10, u10 = compute_loss(10, a)
    assert p10 == 10 * p1
    assert u10 == pytest.approx(10 * u1, abs=0.05)  # tolerance for rounding


def test_compute_loss_site_overrides():
    # Site with higher kwh price and longer sun day
    a = FinancialAssumptions.from_site_settings(
        {"kwh_price_usd": 0.10, "sun_hours_per_day": 5.5}
    )
    assert a.kwh_price_usd == 0.10
    assert a.sun_hours_per_day == 5.5
    _, annual_usd = compute_loss(1, a)
    # 0.5 × 5.5 × 365 × 0.10 = 100.375
    assert annual_usd == 100.38


def test_compute_loss_zero_modules():
    a = FinancialAssumptions()
    power_kw, annual_usd = compute_loss(0, a)
    assert power_kw == 0
    assert annual_usd == 0


def test_negative_modules_clamped():
    a = FinancialAssumptions()
    power_kw, annual_usd = compute_loss(-5, a)
    assert power_kw == 0
    assert annual_usd == 0


def test_assumptions_from_none_returns_defaults():
    a = FinancialAssumptions.from_site_settings(None)
    assert a == FinancialAssumptions()


def test_assumptions_from_partial_settings():
    a = FinancialAssumptions.from_site_settings({"kwh_price_usd": 0.08})
    assert a.kwh_price_usd == 0.08
    assert a.sun_hours_per_day == 4.5  # default kept
