from __future__ import annotations

"""
Configuration constants for electrical-substation inspection heads.

NETA MTS-2019 Table 100.18 — severity bins for energised substations
--------------------------------------------------------------------
The substation severity tier is computed off ΔT-vs-phase-reference at
≥30% load (the ``NETA_LOAD_REFERENCE_PERCENT`` upstream constant). The
bins below are the scaffold-grade encoding of NETA's tier boundaries.
The thermal-anomaly head consumes these and emits a tier string that
``tnv/substation.py`` carries downstream into the punch-list export.

Note: the NETA table is itself owned by the ``compliance`` agent (final
threshold confirmation lives there); this constant is the cv-ml-local
encoding and is provided here so the detection logic is self-contained.
A drift between this constant and the compliance-owned canonical table
must be flagged at review time — do not silently update one side.

Gates that override the tier
----------------------------
cv-ml MUST emit ``severity_tier = None`` (the record carries the
candidate but no tier) in any of:

  - extraction has any blocking quality flag (already gated upstream by
    ``SubstationExtraction.has_blocking_quality_issue()``; included here
    for clarity)
  - ``load_context.inspection_load_class == "unknown"``
  - ``load_context.load_percent`` is known AND is below
    ``NETA_LOAD_REFERENCE_PERCENT`` (30%)
  - ``component_material`` is in ``UNRELIABLE_MATERIALS`` (ε < 0.40 —
    radiometric inversion amplifies any Trefl error; not honest to issue
    an absolute severity)

Corona thresholds
-----------------
NETA does not define corona severity tiers. The thresholds below are
scaffold defaults; utility-specific tuning is required before production
deployment. See the ``corona_detector`` model card for the calibration
plan.

Vegetation thresholds
---------------------
Bounding-box-area cut for emission. True vegetation-encroachment
severity depends on clearance distance to live conductors, which needs
photogrammetry from ``geo/`` — out of scope for the scaffold.
"""


# --- NETA Table 100.18 severity bins -----------------------------------------
#
# IMPORTANT (compliance audit 2026-05-22): ANSI/NETA MTS-2019 Table 100.18
# defines TWO comparison frames, not one:
#
#   (A) ΔT_phase: between similar components under similar load
#         1 - 3 °C    -> Possible deficiency; warrants investigation
#         4 - 15 °C   -> Probable deficiency; repair as time permits
#         > 15 °C     -> Major discrepancy; repair immediately
#         (no fourth tier — there are only THREE phase-comparison tiers.)
#
#   (B) ΔT_ambient: between component and ambient air temperature
#         1 - 10 °C   -> Possible deficiency; warrants investigation
#         11 - 20 °C  -> Probable deficiency; repair as time permits
#         21 - 40 °C  -> Monitor until corrective measures can be accomplished
#         > 40 °C     -> Major discrepancy; repair immediately
#
# The scaffold encoding below is the **fused four-tier mapping** the platform
# uses internally so a single ``severity_tier`` string can be carried on
# every detection regardless of which reference frame was available:
#
#   monitor  <- phase 1-3 °C   (ALWAYS phase-derived; conservative)
#   minor    <- phase 4-14 °C  (last bin before NETA's "major" phase boundary)
#   major    <- phase 15-39 °C OR ambient 21-40 °C (cross-frame fusion)
#   critical <- phase >= 40 °C OR ambient > 40 °C (cross-frame fusion)
#
# This fusion is platform-internal and is NOT a direct quotation of any
# row in NETA Table 100.18. Downstream regulator-facing outputs MUST
# disclose which reference frame produced the tier (carried separately on
# the detection as ``reference_frame in {"phase","ambient"}``).
#
# TODO: confirm the cross-frame fusion encoding against the canonical NETA
#   MTS-2019 Table 100.18 text (available behind ANSI/NETA paywall, ISBN
#   978-1-934932-29-7). A human regulator-side reviewer must sign off on
#   the fusion before any -prod release. Specifically confirm:
#     - the "minor" upper bound 14 °C vs NETA's phase "4-15" inclusive
#       boundary (off-by-one risk);
#     - whether NETA permits the cross-frame fusion at all (some utility
#       MSAs require strict phase-only or strict ambient-only reporting).
NETA_SEVERITY_TIERS: dict[str, tuple[float, float]] = {
    # tier         [min_delta_t_c, max_delta_t_c)  -- see fusion note above
    #
    # 🔴 HALF-OPEN AND CONTIGUOUS, and that is a CORRECTNESS FIX, not a
    # tidy-up. These bounds used to be inclusive-inclusive with integer-looking
    # edges -- (1.0, 3.0), (4.0, 14.0), (15.0, 39.0) -- which left real gaps at
    # 3.0-4.0, 14.0-15.0 and 39.0-40.0. A ΔT landing in a gap matched no tier
    # and fell through the bucketing loop to its defensive `return "critical"`.
    #
    # Measured on the shipped code before this fix:
    #
    #     ΔT_phase 3.1 K  -> "critical"      (NETA's mildest band)
    #     ΔT_phase 14.5 K -> "critical"
    #     ΔT_phase 39.5 K -> "critical"
    #
    # 3.1 K is "possible deficiency, warrants investigation". Reporting it as
    # "repair immediately" to a utility is the worst direction this table can
    # fail in: it burns a crew's trust on the first false emergency, and every
    # subsequent real one is discounted.
    #
    # ⚠️ I wrote here on 2026-09-06 that this was "LATENT today only because
    # `_polygon_pixel_bbox` is a stub, so `severity_tier` is never reached".
    # THAT REASON WAS FALSE: the stub always returned a bbox, so the tier code
    # WAS reached on every component. The conclusion happened to hold for a
    # different reason -- every component was priced off the same central
    # window, so all same-class peaks were byte-identical, the peer filter
    # removed them all, `delta_t_phase` came out None and the tier was
    # suppressed there instead.
    #
    # `_polygon_pixel_bbox` now returns None unconditionally, so no
    # temperature is emitted at all and the tier is genuinely unreachable.
    # It ARMS when the inverse projector lands -- which is exactly when
    # someone will be looking at the bbox, not here.
    "monitor":     (1.0, 4.0),
    "minor":       (4.0, 15.0),
    "major":       (15.0, 40.0),
    "critical":    (40.0, float("inf")),
}
"""Cross-frame fused thermal severity bins. NOT a direct quote of NETA
Table 100.18 — see module docstring for the phase-vs-ambient split and the
fusion rationale. Below 1.0 °C falls into the ``"none"`` bucket (not in
this dict — handled by the bucketing function in
``models/thermal_anomaly_detector.py``)."""

# --- Corona detector — photons/min thresholds (scaffold-grade) ---------------
CORONA_DISCHARGE_THRESHOLDS: dict[str, float] = {
    # TODO: confirm against Ofil DayCor / CoroCAM application-note photon
    # rate guidance and IEEE Std 4-2013 (high-voltage testing techniques)
    # discharge-rate categorisation. NETA does NOT define corona severity
    # tiers. The values below are CV-ML-internal scaffold-grade defaults
    # and MUST NOT be cited to a regulator. Per-utility tuning required
    # before -prod release.
    "minor":    1000.0,      # photons/min
    "major":    10000.0,
    "critical": 50000.0,
}
"""Corona severity thresholds in photons/min. Scaffold-grade — these are
vendor-empirical (Ofil DayCor / CoroCAM) order-of-magnitude defaults and
MUST be re-calibrated per-utility against confirmed corona sites before
any deployment. Below ``"minor"`` -> no detection emitted. NETA MTS-2019
does NOT define corona severity tiers; IEEE 4 is the relevant standard
for discharge-rate methodology but does not codify intensity bins."""


# --- Vegetation encroachment ------------------------------------------------
VEGETATION_MIN_BBOX_PX = 200
"""Minimum bounding-box area (in pixels) for a vegetation candidate to be
emitted at all. Anything smaller is treated as foliage rendering noise or
isolated leaf clusters that are not material to encroachment risk."""


__all__ = [
    "NETA_SEVERITY_TIERS",
    "CORONA_DISCHARGE_THRESHOLDS",
    "VEGETATION_MIN_BBOX_PX",
]
