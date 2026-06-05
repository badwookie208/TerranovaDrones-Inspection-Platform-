"""Atmospheric transmittance for thermal IR (8-14 μm band).

Operational realisation of **IEC TS 62446-3 Annex B**. The IEC clause
mandates correction of measured radiance for atmospheric absorption
along the camera-to-target path; it does not publish a unique closed-
form coefficient set. Practitioners (FLIR, DJI via the FLIR-derived
Thermal SDK, NEC AVIO) use the **FLIR Atmospheric Transmission Model
(ATM)** — a two-term LOWTRAN-derived fit of atmospheric transmittance
vs. distance and water-vapour content. This module ships that fit as
a pure-Python function so the rest of the pipeline can:

  * Record per-mission expected transmittance as part of the
    radiometric provenance audit trail
    (``calibration.atmospheric_transmittance_resolved``).
  * Stand ready to apply per-frame transmittance correction the moment
    the vendor SDK shim lands in
    ``thermography/extract/solar/rjpeg.py`` — the SDK consumes a
    transmittance number directly via ``dirp_set_measurement_params``,
    so this module is the exact value it expects.

This module does **not** invert thermal payloads to °C. The radiometric
inversion lives behind the SDK boundary; this module only computes the
atmospheric attenuation factor that the inversion needs.

References
----------
* IEC TS 62446-3 Annex B (Atmospheric correction for thermal imaging
  of photovoltaic systems).
* FLIR ATM: see Operator's Manual for FLIR T-Series & E-Series cameras,
  §"Atmospheric transmission formula" — the K_atm / α / β coefficients
  below are FLIR's published empirical fit.
"""
from __future__ import annotations

import math

#: Module-level version stamp emitted in the
#: ``calibration.atmospheric_transmittance_resolved`` audit event so a
#: future tweak of the formula (e.g. swap to MODTRAN-derived coefficients)
#: doesn't silently drift the recorded provenance.
FORMULA_VERSION: str = "iec-ts-62446-3-annex-b-flir-atm-v1"

#: Standard sea-level pressure (hPa). Used as the divisor in the optional
#: pressure correction — the FLIR ATM coefficients are calibrated for
#: this pressure.
STANDARD_PRESSURE_HPA: float = 1013.25

# FLIR ATM empirical fit coefficients. Two-term form:
#   τ(d, h) = K_atm · exp(-√d · (α₁ + β₁·√h))
#          + (1 - K_atm) · exp(-√d · (α₂ + β₂·√h))
# Negative β values produce τ that approaches 1 as the path gets short
# enough that the empirical fit is no longer physical; we clip to [0, 1].
_K_ATM: float = 1.9
_ALPHA_1: float = 0.0066
_ALPHA_2: float = 0.0126
_BETA_1: float = -0.0023
_BETA_2: float = -0.0067


def saturated_water_vapor(air_temp_c: float) -> float:
    """Saturated water-vapour content as a function of air temperature.

    FLIR Bell-formula polynomial — the operational saturation-vapour-
    pressure form the ATM coefficients above are calibrated against.
    Units are intentionally dimensionless: the value's meaning is
    "whatever scale gets multiplied by RH/100 to feed the ATM √h term."

    The form:
        ω_sat(T) = exp(1.5587 + 0.06939·T - 2.7816·10⁻⁴·T² + 6.8455·10⁻⁷·T³)
    """
    t = float(air_temp_c)
    return math.exp(
        1.5587
        + 0.06939 * t
        - 2.7816e-4 * t * t
        + 6.8455e-7 * t * t * t
    )


def atmospheric_transmittance(
    *,
    rh_percent: float,
    air_temp_c: float,
    distance_m: float,
    pressure_hpa: float | None = None,
) -> float:
    """Return the FLIR-ATM atmospheric transmittance τ ∈ [0, 1].

    Parameters
    ----------
    rh_percent : float
        Relative humidity in percent, ``0 <= rh <= 100``. Values outside
        this band are clamped — out-of-band is operator error, not a
        scientific edge case.
    air_temp_c : float
        Ambient air temperature in Celsius. Drives the saturated-water-
        vapour calculation.
    distance_m : float
        Camera-to-target distance in metres. Must be non-negative.
        ``0`` returns ``1.0`` (no atmosphere to traverse).
    pressure_hpa : float | None, optional
        Atmospheric pressure in hPa. When provided, the effective path
        length scales linearly by ``pressure_hpa / STANDARD_PRESSURE_HPA``
        — at typical PV-inspection altitudes the correction is < 1% but
        becomes meaningful at high-altitude sites (e.g. Atacama 2000 m).
        ``None`` (the default) treats the path as standard-pressure.

    Returns
    -------
    float
        Transmittance, clamped to ``[0.0, 1.0]``. The FLIR-ATM fit can
        numerically over-shoot at very short distances; the clamp keeps
        downstream callers honest.

    Notes
    -----
    The classic two-term ATM form has known numerical artefacts at
    very short distances (the empirical fit isn't physical below ~1 m).
    For PV inspection ranges (typically 25-100 m AGL on M3T, 50-200 m
    on H30T) the formula behaves well and the clamp is rarely active.
    """
    if distance_m < 0:
        raise ValueError(f"distance_m must be non-negative; got {distance_m}")
    if distance_m == 0:
        return 1.0

    rh = max(0.0, min(100.0, float(rh_percent)))
    h2o = (rh / 100.0) * saturated_water_vapor(air_temp_c)
    sqrt_h2o = math.sqrt(h2o)

    if pressure_hpa is not None:
        effective_distance_m = float(distance_m) * (
            float(pressure_hpa) / STANDARD_PRESSURE_HPA
        )
    else:
        effective_distance_m = float(distance_m)
    sqrt_d = math.sqrt(effective_distance_m)

    term1 = _K_ATM * math.exp(-sqrt_d * (_ALPHA_1 + _BETA_1 * sqrt_h2o))
    term2 = (1.0 - _K_ATM) * math.exp(
        -sqrt_d * (_ALPHA_2 + _BETA_2 * sqrt_h2o)
    )
    tau = term1 + term2
    return max(0.0, min(1.0, tau))
