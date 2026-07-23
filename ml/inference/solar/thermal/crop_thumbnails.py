from __future__ import annotations

"""Per-detection crop thumbnails for the review-queue adjudication card.

The production detector computes each defective module's crop to classify it, then
returns only WGS84 geometry — the pixels are discarded, so a real run's detections
carry no image and the Review queue has nothing to show. This module saves, per
defective module, a **thermal** crop (the °C array colorised) and, when the sibling
visible frame is available, an **RGB** crop of the same module — so the operator
adjudicates on the actual defect, not just numbers. The saved crops double as the
labelled training data the queue→corpus append will need.

Thermal↔RGB mapping is APPROXIMATE. The DJI M3T's thermal (640×512, ~46°×37° FOV)
and wide (4000×3000, ~70°×56° FOV) cameras are co-located but see different fields
of view; the thermal frame is a narrower, centred view inside the wide frame. We
map a thermal pixel box to the visible frame by the FOV ratio about the centre —
good enough to show the operator the right module in RGB, NOT survey-grade
registration (no parallax/lens-distortion correction; the arc's thermal↔RGB
alignment work hit a ~82% floor from per-frame pose jitter). Treat the RGB crop as
a visual cross-reference, the thermal crop as the measurement.
"""

import logging
from pathlib import Path
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)

#: DJI M3T camera fields of view (degrees), derived from sensor/focal geometry:
#: thermal 7.68×6.14 mm @ 9.1 mm ⇒ ~45.8°×37.3°; wide 4/3 @ ~12.3 mm ⇒ ~70.2°×55.8°.
_THERMAL_HFOV, _THERMAL_VFOV = 45.8, 37.3
_WIDE_HFOV, _WIDE_VFOV = 70.2, 55.8

#: Where thumbnails are written (relative to the site's ``analysis/`` dir) and the
#: prefix the stored ``thermal_thumbnail`` / ``rgb_thumbnail`` paths carry, so the
#: operator GUI resolves them against ``<site>/analysis/``.
THUMBNAIL_SUBDIR = "thumbnails"

_OUT = 256  # crop thumbnail is 256×256 (matches the classifier crop size)

# Sun-glint / specular-reflection discriminators, from the 2026-07-23 thermography
# analysis of the real 2026-07-14 Permian flight: normal modules read HSV V≈138 /
# S≈68 under the thermal-hot region; genuine glint reads V>225 / S<20 (near-white,
# saturation-collapsed) and peaks at a non-physical 90–120 °C. The separation is
# wide, so the false-drop risk on a real hot module is near zero.
_GLINT_PEAK_C_NONPHYSICAL = 85.0   # silicon cell can't exceed ~85-90 °C -> specular sun disk
_GLINT_PEAK_C_MIN = 75.0           # below the rail, require RGB corroboration
_GLINT_V_MIN = 225                 # near-white value (HSV V) of a specular highlight
_GLINT_S_MAX = 45                  # saturation collapses at a specular highlight
_GLINT_FOOTPRINT_FRAC = 0.25       # min fraction of the hot footprint that is specular


def _rel(base: str, kind: str) -> str:
    return f"{THUMBNAIL_SUBDIR}/{base}_{kind}.png"


def save_thermal_crop(temp_crop_c: np.ndarray, thumbnail_dir: Path, base: str) -> Optional[str]:
    """Colorise a module's °C crop and save it. Returns the analysis-relative path,
    or None on failure (best-effort — a thumbnail must never sink a detect run)."""
    try:
        import cv2

        arr = np.asarray(temp_crop_c, dtype=np.float32)
        # Per-crop robust contrast stretch (p2–p98) so a mild module still reads.
        lo, hi = np.percentile(arr, 2), np.percentile(arr, 98)
        if not np.isfinite(lo) or not np.isfinite(hi) or hi - lo < 1e-6:
            lo, hi = float(arr.min()), float(arr.max() or lo + 1.0)
        norm = np.clip((arr - lo) / (hi - lo + 1e-9), 0.0, 1.0)
        u8 = (norm * 255).astype(np.uint8)
        colored = cv2.applyColorMap(u8, cv2.COLORMAP_INFERNO)
        thumbnail_dir.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(thumbnail_dir / f"{base}_thermal.png"), colored)
        return _rel(base, "thermal")
    except Exception as exc:  # pragma: no cover — best-effort
        logger.warning("thermal crop thumbnail failed for %s: %s", base, exc)
        return None


def _map_thermal_pt_to_visible(
    x: float, y: float, thermal_hw: tuple[int, int], visible_hw: tuple[int, int]
) -> tuple[float, float]:
    th, tw = thermal_hw
    vh, vw = visible_hw
    # Angle off the optical axis (thermal), then back to visible pixels — both
    # cameras share the axis, so centre maps to centre.
    ax = (x - tw / 2.0) * (_THERMAL_HFOV / tw)
    ay = (y - th / 2.0) * (_THERMAL_VFOV / th)
    vx = vw / 2.0 + ax / (_WIDE_HFOV / vw)
    vy = vh / 2.0 + ay / (_WIDE_VFOV / vh)
    return vx, vy


def warp_visible_to_crop(
    visible_bgr: Optional[np.ndarray],
    thermal_box_px: list,
    thermal_hw: tuple[int, int],
) -> Optional[np.ndarray]:
    """256×256 BGR crop of the same module from the visible frame (FOV-mapped), or
    None. Shared by the RGB thumbnail and the specular-reflection test so the
    (expensive) warp runs once per detection."""
    if visible_bgr is None:
        return None
    try:
        import cv2

        vh, vw = visible_bgr.shape[:2]
        vis_box = np.array(
            [_map_thermal_pt_to_visible(x, y, thermal_hw, (vh, vw)) for x, y in thermal_box_px],
            dtype=np.float32,
        )
        # Same corner order crop_to_array uses, so the module is de-rotated upright
        # and the RGB crop is pixel-aligned to the thermal crop (256×256).
        dst = np.array([[0, _OUT - 1], [0, 0], [_OUT - 1, 0], [_OUT - 1, _OUT - 1]],
                       dtype=np.float32)
        M = cv2.getPerspectiveTransform(vis_box, dst)
        return cv2.warpPerspective(visible_bgr, M, (_OUT, _OUT),
                                   flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    except Exception as exc:  # pragma: no cover — best-effort
        logger.warning("visible warp failed: %s", exc)
        return None


def save_bgr_crop(crop_bgr: Optional[np.ndarray], thumbnail_dir: Path, base: str) -> Optional[str]:
    """Save a pre-warped 256×256 BGR crop as ``<base>_rgb.png``; rel path or None."""
    if crop_bgr is None:
        return None
    try:
        import cv2

        thumbnail_dir.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(thumbnail_dir / f"{base}_rgb.png"), crop_bgr)
        return _rel(base, "rgb")
    except Exception as exc:  # pragma: no cover — best-effort
        logger.warning("rgb crop save failed for %s: %s", base, exc)
        return None


def save_rgb_crop(
    visible_bgr: Optional[np.ndarray],
    thermal_box_px: list,
    thumbnail_dir: Path,
    base: str,
    thermal_hw: tuple[int, int],
) -> Optional[str]:
    """Convenience: warp the module out of the visible frame and save it."""
    return save_bgr_crop(warp_visible_to_crop(visible_bgr, thermal_box_px, thermal_hw),
                         thumbnail_dir, base)


def is_specular_reflection(
    thermal_crop_c: np.ndarray,
    visible_crop_bgr: Optional[np.ndarray],
    peak_temp_c: Optional[float],
) -> bool:
    """True when a module's hot region is a specular sun reflection, not a defect.

    A non-physical peak (>85 °C for silicon) is glint outright. Otherwise the hot
    footprint (thermal pixels within 2 °C of the peak) must co-locate with a
    near-white, saturation-collapsed patch in the co-registered 256×256 RGB crop —
    the literal "cross-check with RGB" IEC TS 62446-3 prescribes for
    ``reflection_artifact``. Best-effort: any error ⇒ not-glint (keep the detection).
    """
    if peak_temp_c is not None and peak_temp_c > _GLINT_PEAK_C_NONPHYSICAL:
        return True
    if visible_crop_bgr is None or peak_temp_c is None or peak_temp_c < _GLINT_PEAK_C_MIN:
        return False
    try:
        import cv2

        t = np.asarray(thermal_crop_c, dtype=np.float32)
        foot = t >= (float(peak_temp_c) - 2.0)
        if int(foot.sum()) < 4:
            return False
        hsv = cv2.cvtColor(visible_crop_bgr, cv2.COLOR_BGR2HSV)
        V = hsv[..., 2].astype(np.float32)[foot]
        S = hsv[..., 1].astype(np.float32)[foot]
        spec_frac = float(np.mean((V >= _GLINT_V_MIN) & (S <= _GLINT_S_MAX)))
        return (
            spec_frac >= _GLINT_FOOTPRINT_FRAC
            or (float(np.median(V)) >= 210 and float(np.median(S)) <= _GLINT_S_MAX)
        )
    except Exception as exc:  # pragma: no cover — best-effort
        logger.warning("specular test failed: %s", exc)
        return False


def resolve_visible_frame(extraction_provenance: dict) -> Optional[np.ndarray]:
    """Load the sibling ``_V`` visible frame for a thermal extraction, or None.

    Derives ``…_V.JPG`` from the ``_T.JPG`` path in ``provenance.raw_paths`` (the
    DJI M3T writes the pair side by side). Best-effort: missing key / file / decode
    all yield None (⇒ thermal-only card)."""
    raw_paths = extraction_provenance.get("raw_paths") if isinstance(extraction_provenance, dict) else None
    if not raw_paths:
        return None
    try:
        import cv2

        for p in raw_paths:
            ps = str(p)
            if "_T.JPG" in ps.upper() or ps.upper().endswith("_T.JPG"):
                # Preserve the original case of the _T token where possible.
                for a, b in (("_T.JPG", "_V.JPG"), ("_t.jpg", "_v.jpg"), ("_T.jpg", "_V.jpg")):
                    cand = Path(ps.replace(a, b))
                    if cand.is_file():
                        img = cv2.imread(str(cand))
                        if img is not None:
                            return img
        return None
    except Exception as exc:  # pragma: no cover — best-effort
        logger.warning("visible frame resolve failed: %s", exc)
        return None


__all__ = [
    "THUMBNAIL_SUBDIR",
    "save_thermal_crop",
    "save_rgb_crop",
    "save_bgr_crop",
    "warp_visible_to_crop",
    "is_specular_reflection",
    "resolve_visible_frame",
]
