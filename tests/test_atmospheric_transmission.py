"""Tests for thermography.standards.atmospheric_transmission.

The FLIR-ATM fit is an empirical model with no closed-form analytic
truth; coverage strategy is monotonic-property tests plus a small set
of sanity-check absolute values around the typical PV inspection
operating point (25 °C, 50% RH, 30 m AGL).
"""
from __future__ import annotations

import math

import pytest

from thermography.standards.atmospheric_transmission import (
    FORMULA_VERSION,
    STANDARD_PRESSURE_HPA,
    atmospheric_transmittance,
    saturated_water_vapor,
)


# --------------------------------------------------------------------------- #
# Pure-formula identity properties                                             #
# --------------------------------------------------------------------------- #


def test_distance_zero_is_unity():
    """No path -> no atmosphere -> transmittance is exactly 1."""
    tau = atmospheric_transmittance(
        rh_percent=50.0, air_temp_c=25.0, distance_m=0.0
    )
    assert tau == 1.0


def test_transmittance_is_in_unit_band():
    """The formula's clamp guarantees τ ∈ [0, 1] for any input.
    Verified across a grid that includes the empirical-fit's short-
    distance overshoot and the long-distance underflow."""
    for d in (0.1, 1.0, 30.0, 100.0, 500.0, 2000.0):
        for rh in (0.0, 25.0, 50.0, 75.0, 100.0):
            for t in (-10.0, 0.0, 25.0, 40.0):
                tau = atmospheric_transmittance(
                    rh_percent=rh, air_temp_c=t, distance_m=d
                )
                assert 0.0 <= tau <= 1.0, (
                    f"τ={tau} out of band for d={d} rh={rh} t={t}"
                )


def test_rh_above_100_is_clamped():
    """Operator typo (110% RH) is clamped to 100, not propagated."""
    a = atmospheric_transmittance(
        rh_percent=100.0, air_temp_c=25.0, distance_m=30.0
    )
    b = atmospheric_transmittance(
        rh_percent=110.0, air_temp_c=25.0, distance_m=30.0
    )
    assert a == b


def test_negative_rh_is_clamped():
    a = atmospheric_transmittance(
        rh_percent=0.0, air_temp_c=25.0, distance_m=30.0
    )
    b = atmospheric_transmittance(
        rh_percent=-5.0, air_temp_c=25.0, distance_m=30.0
    )
    assert a == b


def test_negative_distance_raises():
    """Negative distance is a programming error — surface it."""
    with pytest.raises(ValueError):
        atmospheric_transmittance(
            rh_percent=50.0, air_temp_c=25.0, distance_m=-1.0
        )


# --------------------------------------------------------------------------- #
# Monotonic properties                                                         #
# --------------------------------------------------------------------------- #


def test_transmittance_decreases_with_distance():
    """At fixed RH and T, longer path -> more absorption -> lower τ.
    The strict monotonic property is the most diagnostic anchor we
    have for a formula whose absolute values come from an empirical
    fit."""
    last = 1.0
    for d in (1.0, 10.0, 30.0, 100.0, 300.0, 1000.0):
        tau = atmospheric_transmittance(
            rh_percent=50.0, air_temp_c=25.0, distance_m=d
        )
        assert tau < last, (
            f"τ at d={d} ({tau}) not strictly less than previous ({last})"
        )
        last = tau


def test_transmittance_decreases_with_rh():
    """Wetter air -> more water-vapour absorption -> lower τ.
    At fixed distance and air temperature."""
    taus = [
        atmospheric_transmittance(
            rh_percent=rh, air_temp_c=25.0, distance_m=100.0
        )
        for rh in (10.0, 30.0, 50.0, 70.0, 90.0)
    ]
    for a, b in zip(taus, taus[1:]):
        assert b < a, f"τ did not decrease with RH: {taus}"


def test_transmittance_decreases_with_temperature_at_fixed_rh():
    """At fixed RH, higher T -> higher absolute humidity -> more
    absorption -> lower τ. (Relative humidity 50% at 40 °C carries
    more water mass than 50% at 0 °C.)"""
    taus = [
        atmospheric_transmittance(
            rh_percent=50.0, air_temp_c=t, distance_m=100.0
        )
        for t in (-10.0, 0.0, 10.0, 25.0, 40.0)
    ]
    for a, b in zip(taus, taus[1:]):
        assert b < a, f"τ did not decrease with temperature: {taus}"


# --------------------------------------------------------------------------- #
# Pressure correction                                                          #
# --------------------------------------------------------------------------- #


def test_pressure_at_standard_is_identity():
    """P = STANDARD_PRESSURE_HPA should give the same τ as omitting
    pressure — the correction term is multiplicative by P / P_std."""
    a = atmospheric_transmittance(
        rh_percent=50.0, air_temp_c=25.0, distance_m=100.0
    )
    b = atmospheric_transmittance(
        rh_percent=50.0,
        air_temp_c=25.0,
        distance_m=100.0,
        pressure_hpa=STANDARD_PRESSURE_HPA,
    )
    assert math.isclose(a, b, rel_tol=1e-12)


def test_lower_pressure_increases_transmittance():
    """High-altitude operation (lower pressure) shortens the effective
    path length and so increases τ — useful at sites like Atacama
    (~750 hPa) where the correction is meaningful."""
    sea_level = atmospheric_transmittance(
        rh_percent=50.0,
        air_temp_c=25.0,
        distance_m=100.0,
        pressure_hpa=STANDARD_PRESSURE_HPA,
    )
    high_altitude = atmospheric_transmittance(
        rh_percent=50.0,
        air_temp_c=25.0,
        distance_m=100.0,
        pressure_hpa=750.0,
    )
    assert high_altitude > sea_level


# --------------------------------------------------------------------------- #
# Sanity-check absolute values around the typical PV operating point           #
# --------------------------------------------------------------------------- #


def test_typical_pv_inspection_transmittance_is_high():
    """PV inspection at 30 m AGL on a temperate clear day (25 °C / 50%
    RH) should have very high atmospheric transmittance — the
    radiometric correction is small. Asserting a wide band so the
    test isn't fragile against future coefficient revisions: τ should
    sit in [0.85, 1.0]. The reviewer can read the docstring + the
    FLIR-ATM cite to see why this is the right band."""
    tau = atmospheric_transmittance(
        rh_percent=50.0, air_temp_c=25.0, distance_m=30.0
    )
    assert 0.85 <= tau <= 1.0


def test_long_distance_humid_transmittance_is_lower():
    """200 m at 90% RH / 35 °C is a humid tropical inspection; τ
    should fall meaningfully below the temperate short-range value
    but still be > 0.5 (otherwise the formula's clearly broken)."""
    tau = atmospheric_transmittance(
        rh_percent=90.0, air_temp_c=35.0, distance_m=200.0
    )
    assert 0.5 < tau < 0.95


# --------------------------------------------------------------------------- #
# saturated_water_vapor helper                                                 #
# --------------------------------------------------------------------------- #


def test_saturated_water_vapor_is_monotonic_in_temperature():
    """Saturation vapour content is a strictly increasing function of
    temperature over the operational range."""
    values = [saturated_water_vapor(t) for t in (-10, 0, 10, 25, 40)]
    for a, b in zip(values, values[1:]):
        assert b > a


def test_saturated_water_vapor_at_25c_matches_bell_polynomial():
    """Pin the Bell-polynomial value at T = 25 °C so a future refactor
    that swaps coefficients (e.g. for a MODTRAN-derived form) cannot
    silently change the result. Computed from the polynomial in the
    module docstring — see test description for the arithmetic."""
    # 1.5587 + 0.06939*25 - 2.7816e-4*625 + 6.8455e-7*15625
    # = 1.5587 + 1.73475 - 0.17385 + 0.01070
    # = 3.1303
    # exp(3.1303) ≈ 22.882
    assert math.isclose(saturated_water_vapor(25.0), 22.882, rel_tol=5e-4)


# --------------------------------------------------------------------------- #
# Formula version drift guard                                                  #
# --------------------------------------------------------------------------- #


def test_formula_version_string_is_versioned():
    """FORMULA_VERSION is emitted in the
    calibration.atmospheric_transmittance_resolved audit event. A
    future coefficient swap MUST bump this string so historical audit
    log records remain interpretable."""
    assert FORMULA_VERSION == "iec-ts-62446-3-annex-b-flir-atm-v1"
