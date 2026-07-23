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


def save_rgb_crop(
    visible_bgr: Optional[np.ndarray],
    thermal_box_px: list,
    thumbnail_dir: Path,
    base: str,
    thermal_hw: tuple[int, int],
) -> Optional[str]:
    """Crop the same module from the visible frame (FOV-mapped) and save it.

    ``visible_bgr`` is the loaded ``_V`` frame (BGR) or None. ``thermal_box_px`` is
    the module's 4 corners in thermal-frame pixels (``crop_box_px``). Returns the
    analysis-relative path, or None (no visible frame / failure)."""
    if visible_bgr is None:
        return None
    try:
        import cv2

        vh, vw = visible_bgr.shape[:2]
        vis_box = np.array(
            [_map_thermal_pt_to_visible(x, y, thermal_hw, (vh, vw)) for x, y in thermal_box_px],
            dtype=np.float32,
        )
        # Same corner order crop_to_array uses, so the module is de-rotated upright.
        dst = np.array([[0, _OUT - 1], [0, 0], [_OUT - 1, 0], [_OUT - 1, _OUT - 1]],
                       dtype=np.float32)
        M = cv2.getPerspectiveTransform(vis_box, dst)
        crop = cv2.warpPerspective(visible_bgr, M, (_OUT, _OUT),
                                   flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        thumbnail_dir.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(thumbnail_dir / f"{base}_rgb.png"), crop)
        return _rel(base, "rgb")
    except Exception as exc:  # pragma: no cover — best-effort
        logger.warning("rgb crop thumbnail failed for %s: %s", base, exc)
        return None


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
    "resolve_visible_frame",
]
