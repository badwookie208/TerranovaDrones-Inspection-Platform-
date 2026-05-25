from __future__ import annotations

"""
Configuration constants for methane-plume detection heads.

Detection / clustering knobs are tunable; the regulatory-class thresholds are
reconciled by ``compliance`` as follows (audit 2026-05-22):

  - ``"super_emitter": 100.0`` -> CONFIRMED against EPA OOOOb final rule,
    40 CFR 60.5371b ("Super-emitter event" defined as a quantified
    emission rate of 100 kg/hr of methane or greater; provisions effective
    2027-01-22).
  - ``"high" / "medium" / "low"`` -> PLATFORM-INTERNAL tiers below the
    EPA super-emitter threshold. EPA OOOOb does not define sub-tier
    quantitative bins; these values are the platform's internal triage
    bands for operator-side prioritization, NOT regulator-facing. They are
    consistent with widely used research conventions
    (super-emitter = >=100 kg/hr; "large" leak ~10 kg/hr; "moderate" ~1
    kg/hr; "minimum-actionable" ~0.1 kg/hr) but are NOT codified in any
    federal rule. State-level analogues (CO ECMC Rule 903, NM 19.15.27
    NMAC, CA SB-1383, EPA Subpart W) use different categorical schemes
    (frequency-of-detection thresholds, "high-bleed" component definitions,
    not mass-rate bins) and DO NOT supply numeric mass-rate bin edges that
    map cleanly onto this dict — see ``compliance/jurisdictions/`` for
    the state-by-state reconciliation.

  - PHMSA 49 CFR 192 (gas pipelines) uses incident-reporting at 3 MMCF
    unintentional release (not mass-rate kg/hr) plus the Jan 17 2025 final
    LDAR rule's 5 ppm-at-5-ft instrument-sensitivity standard. NEITHER
    contributes a mass-rate bin edge usable here.

DO NOT cite the ``"high" / "medium" / "low"`` tiers to a regulator as if
they were regulatory thresholds; the only regulator-anchored value in
this dict is ``"super_emitter"``.
"""

# --- TDLAS DBSCAN clustering --------------------------------------------------
# eps is in **metres** in the projected (UTM) CRS, not raw degrees.
DBSCAN_TDLAS_EPS: float = 5.0
DBSCAN_TDLAS_MIN_SAMPLES: int = 4

# --- Hyperspectral z-score thresholding ---------------------------------------
# Sigma above the robust (MAD-scaled) background median.
HYPERSPECTRAL_Z_THRESHOLD: float = 3.5
# Minimum connected-component area in pixels to be considered a plume candidate.
HYPERSPECTRAL_MIN_PIXELS: int = 9

# --- Regulatory class thresholds ---------------------------------------------
# Bin upper-edges are exclusive lower-edges of the *next* tier; that is, a leak
# at exactly 100.0 kg/hr classifies as ``super_emitter``. A leak below the
# ``low`` threshold classifies as ``below_threshold``.
REGULATORY_CLASS_THRESHOLDS_KG_HR: dict[str, float] = {
    # super_emitter: 100 kg/hr CH4 per EPA Methane Rule, 40 CFR 60.5371b
    # ("Super-emitter event"), final rule published 2024-03-08;
    # super-emitter response program provisions effective 2027-01-22.
    "super_emitter": 100.0,
    # The bins below are PLATFORM-INTERNAL triage bands and are NOT codified
    # in any federal regulation. They are consistent with widely used research
    # conventions but must not be cited to regulators as legal thresholds.
    # TODO: confirm "high" 10.0 kg/hr against an authoritative published
    #   source (e.g. EPA Methane Challenge tiering or Carbon Mapper plume
    #   categorisation white paper) before any customer-facing severity scale
    #   is anchored to this value.
    "high":          10.0,
    # TODO: confirm "medium" 1.0 kg/hr against an authoritative published
    #   source. No regulator defines a 1 kg/hr categorical edge.
    "medium":        1.0,
    # TODO: confirm "low" 0.1 kg/hr against an authoritative published
    #   source. Sits below typical OGI / hyperspectral noise floor; treat as
    #   a candidate-only threshold pending sensitivity calibration.
    "low":           0.1,
}


__all__ = [
    "DBSCAN_TDLAS_EPS",
    "DBSCAN_TDLAS_MIN_SAMPLES",
    "HYPERSPECTRAL_Z_THRESHOLD",
    "HYPERSPECTRAL_MIN_PIXELS",
    "REGULATORY_CLASS_THRESHOLDS_KG_HR",
]
