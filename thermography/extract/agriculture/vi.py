"""
Vegetation index computation.

These are REAL implementations — the math is well-defined and there is no
benefit to stubbing it. Each function operates on per-pixel band arrays and
returns the index map at the same spatial shape.

All implementations follow this convention:
  - Input arrays are float32 in [0, 1] reflectance (post-panel-reference).
    Integer DN inputs are not supported — convert upstream.
  - Output is float32 at the same shape.
  - Divide-by-zero is suppressed with a small ``eps`` (default 1e-6) added
    to the denominator. The alternative (NaN propagation) loses too many
    pixels at canopy edges where one band can dip to true zero.
  - NaN inputs propagate to NaN outputs. Callers that want masked output
    should pre-mask or post-mask with ``np.where``.

Why these five
--------------
NDVI    - The historical baseline. Saturates above LAI ~3 (mid-season dense
          canopy) and is insensitive to chlorophyll change in dense crops;
          we still emit it for backward compatibility with prior-year
          dashboards.
NDRE    - Uses red-edge in place of red. Sensitive to chlorophyll change
          well before NDVI shows movement; the workhorse for in-season N
          recommendation in corn and wheat.
GNDVI   - Green-based variant. Less sensitive to atmospheric haze; useful
          when DLS-corrected reflectance is unavailable.
SAVI    - Soil-Adjusted VI. Better than NDVI when canopy cover is sparse
          (early growth, between rows in row crops at V4-V6) because the
          soil-line correction reduces background bias.
MCARI   - Modified Chlorophyll Absorption in Reflectance Index. Less
          sensitive to LAI variation than NDRE; the index of choice when
          comparing chlorophyll-per-leaf-area across blocks of differing
          stand density.

Notes
-----
- We do NOT clip outputs to [-1, +1]. Out-of-range values are diagnostic —
  a > 1.0 NDVI usually means the panel reference was off or the NIR band
  saturated; cv-ml's review UI surfaces this and the upstream extractor
  raises ``saturated`` independently.
- MCARI uses the original Daughtry et al. 2000 formulation. The MCARI/OSAVI
  ratio (later refinement) is out of scope here — add as a separate
  function when an agronomic interpreter needs it.
"""
from __future__ import annotations

from typing import Any, Iterable

# Lazy import — keep this module importable without numpy installed so a
# thin scheduler worker can pull in the contract / quality flags without
# the full numerical stack. Functions raise at call time if numpy is
# missing.
try:  # pragma: no cover
    import numpy as np
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]


__version__ = "0.1.0"


def _require_numpy() -> "Any":
    """Return numpy or raise a helpful error."""
    if np is None:  # pragma: no cover
        raise ImportError(
            "numpy is required for vegetation index computation. "
            "Install numpy and re-import."
        )
    return np


# ---------------------------------------------------------------------------
# Single-index helpers
# ---------------------------------------------------------------------------


def ndvi(nir, red, eps: float = 1e-6):
    """Normalised Difference Vegetation Index.

    NDVI = (NIR - RED) / (NIR + RED + eps)

    Range: [-1, +1] (well-vegetated canopy typically 0.6-0.9; bare soil
    0.1-0.2; water < 0). Saturates above LAI ~3.
    """
    _np = _require_numpy()
    nir = _np.asarray(nir, dtype=_np.float32)
    red = _np.asarray(red, dtype=_np.float32)
    return ((nir - red) / (nir + red + eps)).astype(_np.float32)


def ndre(nir, red_edge, eps: float = 1e-6):
    """Normalised Difference Red Edge.

    NDRE = (NIR - RED_EDGE) / (NIR + RED_EDGE + eps)

    Range: [-1, +1]. Sensitive to chlorophyll change earlier than NDVI; the
    standard for mid-to-late-season N status in corn and wheat.
    """
    _np = _require_numpy()
    nir = _np.asarray(nir, dtype=_np.float32)
    red_edge = _np.asarray(red_edge, dtype=_np.float32)
    return ((nir - red_edge) / (nir + red_edge + eps)).astype(_np.float32)


def gndvi(nir, green, eps: float = 1e-6):
    """Green Normalised Difference Vegetation Index.

    GNDVI = (NIR - GREEN) / (NIR + GREEN + eps)

    Range: [-1, +1]. Chlorophyll-content proxy; less sensitive to
    atmospheric haze than NDVI.
    """
    _np = _require_numpy()
    nir = _np.asarray(nir, dtype=_np.float32)
    green = _np.asarray(green, dtype=_np.float32)
    return ((nir - green) / (nir + green + eps)).astype(_np.float32)


def savi(nir, red, L: float = 0.5, eps: float = 1e-6):
    """Soil-Adjusted Vegetation Index.

    SAVI = ((NIR - RED) / (NIR + RED + L + eps)) * (1 + L)

    ``L`` is the soil-brightness correction (Huete 1988). L=0 reduces to
    NDVI; L=1 maximises soil correction at the cost of dynamic range; L=0.5
    is the standard for moderate-cover canopies (V4 - R1 in corn). Range
    varies with L; for L=0.5 typical canopy ~0.4-0.8, bare soil ~0.1.
    Better than NDVI for early-growth low-cover scenes.
    """
    _np = _require_numpy()
    nir = _np.asarray(nir, dtype=_np.float32)
    red = _np.asarray(red, dtype=_np.float32)
    return (((nir - red) / (nir + red + L + eps)) * (1.0 + L)).astype(_np.float32)


def mcari(red_edge, red, green, eps: float = 1e-6):
    """Modified Chlorophyll Absorption in Reflectance Index.

    MCARI = ((RE - R) - 0.2 * (RE - G)) * (RE / (R + eps))

    Daughtry et al. 2000. Tracks chlorophyll-per-leaf-area; less sensitive
    to LAI variation than NDRE. Useful when comparing blocks of differing
    stand density at a common growth stage. The index has no fixed range
    (it is an absorption-depth × ratio product) — typical healthy canopy
    values fall ~0.2-2.0 but vary heavily with sensor calibration.
    """
    _np = _require_numpy()
    red_edge = _np.asarray(red_edge, dtype=_np.float32)
    red = _np.asarray(red, dtype=_np.float32)
    green = _np.asarray(green, dtype=_np.float32)
    return (
        ((red_edge - red) - 0.2 * (red_edge - green))
        * (red_edge / (red + eps))
    ).astype(_np.float32)


# ---------------------------------------------------------------------------
# Composite helper
# ---------------------------------------------------------------------------


# Per-index required-band list. Used by ``compute_standard_vis`` to
# gracefully skip an index when the source camera lacks one of its inputs.
INDEX_REQUIRED_BANDS: dict[str, tuple[str, ...]] = {
    "ndvi":  ("nir", "red"),
    "ndre":  ("nir", "red_edge"),
    "gndvi": ("nir", "green"),
    "savi":  ("nir", "red"),
    "mcari": ("red_edge", "red", "green"),
}


def compute_standard_vis(
    bands: dict,
    *,
    indices: Iterable[str] = ("ndvi", "ndre", "gndvi", "savi", "mcari"),
    savi_L: float = 0.5,
    eps: float = 1e-6,
) -> dict:
    """Compute the standard suite of vegetation indices from a band dict.

    Parameters
    ----------
    bands : dict[str, np.ndarray]
        Per-band reflectance arrays. Keys are canonical band names
        (``"blue"``, ``"green"``, ``"red"``, ``"red_edge"``, ``"nir"``).
        Missing bands cause the dependent indices to be skipped silently
        — this is intentional, so callers do not need to know which
        indices a given camera (e.g. a four-band Phantom Multispectral
        without red-edge) can support.
    indices : Iterable[str]
        Subset of ``INDEX_REQUIRED_BANDS`` keys to attempt.
    savi_L : float
        L parameter for SAVI; defaults to 0.5 (moderate cover).
    eps : float
        Divide-by-zero guard.

    Returns
    -------
    dict[str, np.ndarray]
        Computed indices only — indices for which any required band is
        absent from ``bands`` are NOT in the output. Caller can detect
        which were skipped by set-differencing requested vs. returned keys.
    """
    out: dict[str, np.ndarray] = {}
    for name in indices:
        required = INDEX_REQUIRED_BANDS.get(name)
        if required is None:
            # Unknown index name; skip silently rather than raise — caller
            # can detect by absence from the returned dict.
            continue
        if not all(b in bands for b in required):
            # Skip this index — required band missing.
            continue
        if name == "ndvi":
            out["ndvi"] = ndvi(bands["nir"], bands["red"], eps=eps)
        elif name == "ndre":
            out["ndre"] = ndre(bands["nir"], bands["red_edge"], eps=eps)
        elif name == "gndvi":
            out["gndvi"] = gndvi(bands["nir"], bands["green"], eps=eps)
        elif name == "savi":
            out["savi"] = savi(bands["nir"], bands["red"], L=savi_L, eps=eps)
        elif name == "mcari":
            out["mcari"] = mcari(
                bands["red_edge"], bands["red"], bands["green"], eps=eps
            )
    return out


__all__ = [
    "ndvi",
    "ndre",
    "gndvi",
    "savi",
    "mcari",
    "compute_standard_vis",
    "INDEX_REQUIRED_BANDS",
]
