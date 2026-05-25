from __future__ import annotations

"""
Configuration constants for agriculture inspection heads.

What lives here vs upstream
---------------------------
The agronomic thresholds in this file are **scaffold defaults**. The eventual
production thresholds are crop / growth-stage / region specific and must be
confirmed by the agronomy team before any candidate-or-higher promotion. The
upstream extraction contract (``thermography.extract.agriculture``) deliberately
does NOT carry agronomic thresholds because agriculture has no IEC / NETA
equivalent of a universal severity scale (unlike solar PV).

The two GSD ceilings (``GSD_MAX_PLANT_COUNT_M_PER_PX``,
``GSD_MAX_INDEX_BLOCK_M_PER_PX``) live upstream because they gate the
extractor's quality flags — not here.

Maintenance rule
----------------
When the agronomy team supplies crop / growth-stage / region specific bins,
populate ``CROP_STAGE_VIGOR_BINS`` keyed by ``(crop_type, bbch_min, bbch_max)``
and route through ``_resolve_vigor_bins`` in the segmenter head. Do NOT
overwrite ``VIGOR_NDVI_BINS`` (the universal fallback).
"""


# ---------------------------------------------------------------------------- #
# Crop-stress vigor bins                                                        #
# ---------------------------------------------------------------------------- #
# Scaffold defaults — agronomy override expected per crop x growth stage.
# Bins are (min_inclusive, max_exclusive) on NDVI ∈ [-1, +1].
#
# Compliance note (2026-05-22 audit): agriculture has no IEC/NETA-equivalent
# REGULATOR-defined NDVI severity scale; USDA NASS publishes CIPSEA-protected
# aggregate statistics but does NOT codify NDVI bin edges. Common precision-ag
# extension publications use "<0.2 severe stress / 0.2-0.5 moderate /
# >0.5 healthy" as a rough rule of thumb (see e.g. Alabama Cooperative
# Extension Service vegetation-index guidance), which the bins below
# generalise upward to cover row-crop canopies at peak vigour. These are
# operator-side advisory bins, not regulator-facing.
#
# TODO: confirm 0.40 / 0.65 break points against per-crop / per-BBCH stage
#   agronomy tables (USDA NRCS, regional ag-extension publications, or the
#   tenant's own agronomy team). Do NOT cite these to a USDA NASS reporting
#   workflow; that workflow consumes ground-truth tabular data, not derived
#   NDVI bins.
VIGOR_NDVI_BINS: dict[str, tuple[float, float]] = {
    "low":    (-1.0, 0.40),    # bare soil / severe stress
    "medium": (0.40, 0.65),    # moderate canopy
    "high":   (0.65, 1.0001),  # full vigour (upper bound is open to catch 1.0)
}

# Crop-specific overrides keyed by (crop_type, bbch_min, bbch_max).
# Populated only as agronomy confirms each crop / stage band. The scaffold
# release ships an empty table; the segmenter head falls back to the universal
# ``VIGOR_NDVI_BINS`` whenever no override matches.
CROP_STAGE_VIGOR_BINS: dict[tuple[str, int, int], dict[str, tuple[float, float]]] = {
    # Examples (commented out until agronomy confirms):
    # ("corn", 13, 18):   {"low": (-1.0, 0.35), "medium": (0.35, 0.60), "high": (0.60, 1.0001)},  # V3-V8
    # ("corn", 61, 73):   {"low": (-1.0, 0.55), "medium": (0.55, 0.75), "high": (0.75, 1.0001)},  # R1-R3
    # ("soybean", 13, 19): {...},
}


# ---------------------------------------------------------------------------- #
# Plant-counter signal/noise filter                                             #
# ---------------------------------------------------------------------------- #

PLANT_DETECTION_MIN_PX: int = 9
"""Minimum bounding-box area in projected pixels for a plant candidate. ~3x3 px
at 2 cm/px ≈ 6x6 cm plant footprint — scaffold. Real value must be calibrated
against the production density-map architecture once trained weights exist."""


# ---------------------------------------------------------------------------- #
# Weed-detector heuristics (statistical, no learned head yet)                   #
# ---------------------------------------------------------------------------- #

WEED_EXG_THRESHOLD: float = 0.15
"""Excess Green index threshold (``2G - R - B`` on normalised [0, 1] linear
RGB). Above this we treat a pixel as "vegetation"; the row mask subtracts
intra-row crop pixels. Scaffold default — tune per crop residue / soil regime."""

WEED_BROADLEAF_ECCENTRICITY_MAX: float = 0.7
"""Connected-component eccentricity threshold separating broadleaf vs grass
weeds. Broadleaf weeds (e.g. pigweed, lambsquarter) project rounder regions
(eccentricity ~0.3-0.6); grasses (e.g. foxtail, crabgrass) project elongated
regions (eccentricity ~0.85-0.99). Rosette-form weeds (e.g. dandelion early)
defeat this heuristic — documented as a known failure mode on the card."""


# ---------------------------------------------------------------------------- #
# NDVI canopy / soil / water masks                                              #
# ---------------------------------------------------------------------------- #

NDVI_WATER_THRESHOLD: float = -0.1
"""Pixels with NDVI below this are likely water bodies (irrigation pond, ponded
flood-irrigated field). Excluded from field-median statistics."""

NDVI_BARE_SOIL_THRESHOLD: float = 0.15
"""Pixels with NDVI between ``NDVI_WATER_THRESHOLD`` and this are likely bare
soil / residue (between rows, post-tillage). Excluded from field-median
statistics so the median reflects canopy vigour, not soil fraction."""


# ---------------------------------------------------------------------------- #
# Crop-stress severity bins on NDVI deficit-vs-field-median                     #
# ---------------------------------------------------------------------------- #
# ``severity`` is a generic field on ``AgricultureDetection`` (no IEC/NETA
# analogue). For crop-stress the input is ``mean_ndvi - field_median_ndvi``:
# a negative value means "below field median" i.e. relatively stressed.
# Bins are (min_inclusive, max_exclusive), more-negative-is-worse.
#
# Compliance note (2026-05-22 audit): no federal or state ag regulator
# defines deficit-vs-field-median bin edges. These are platform-internal
# advisory bins. USDA NASS / CIPSEA confidentiality (7 U.S.C. § 2276 and
# CIPSEA 2018) protects per-farm reported data; the platform's own
# tenant-isolation contract is the binding control for these derived bins.
#
# TODO: confirm the -0.20 / -0.10 / -0.05 break points against per-crop
#   agronomy guidance (e.g. PSU / UC-Davis / land-grant extension service
#   precision-ag publications) for each tenant before -prod release.
STRESS_SEVERITY_BINS_BY_DEFICIT: dict[str, tuple[float, float]] = {
    "high":    (-2.0, -0.20),
    "medium":  (-0.20, -0.10),
    "low":     (-0.10, -0.05),
    "monitor": (-0.05, 0.0),
}


# ---------------------------------------------------------------------------- #
# Weed coverage severity bins                                                   #
# ---------------------------------------------------------------------------- #

WEED_COVERAGE_SEVERITY_BINS: dict[str, float] = {
    # severity -> minimum fraction (inclusive lower bound).
    "high":    0.30,
    "medium":  0.15,
    "low":     0.05,
    # everything below 0.05 -> "monitor"
}


__all__ = [
    "VIGOR_NDVI_BINS",
    "CROP_STAGE_VIGOR_BINS",
    "PLANT_DETECTION_MIN_PX",
    "WEED_EXG_THRESHOLD",
    "WEED_BROADLEAF_ECCENTRICITY_MAX",
    "NDVI_WATER_THRESHOLD",
    "NDVI_BARE_SOIL_THRESHOLD",
    "STRESS_SEVERITY_BINS_BY_DEFICIT",
    "WEED_COVERAGE_SEVERITY_BINS",
]
