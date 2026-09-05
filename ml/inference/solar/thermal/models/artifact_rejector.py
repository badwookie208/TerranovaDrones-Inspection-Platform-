from __future__ import annotations

"""Artifact rejector — scores how ARTIFACT-LIKE a solar thermal detection is.

Trained on the 500 operator adjudications of Permian block 087
(``docs/scoping/ground-gate-ceiling-2026-08-13.md``), which established that the
hand-tuned RGB gates cannot separate ground from real defects at any threshold —
their best single feature reaches AUC 0.624 — while a model over many crop
features reaches **0.963**.

⚠️ **THIS SCORES; IT DOES NOT REJECT.** At ``-candidate`` the score is recorded on
the detection and used to ORDER the review queue, nothing else. Ranking cannot
drop a defect, so it delivers the operator benefit with none of the risk, and it
generates the held-out labels that promotion would need. Turning it into a
rejection gate is an owner decision on a measured defect-loss cost, not a
follow-on refactor.

🔴 **Input contract: the thermal crop must be REAL °C.** The saved
``*_thermal.png`` thumbnails carry ``save_thermal_crop``'s per-crop p2–p98
stretch — measured across 400 crops, p99 and p100 have sd **0.0** (constant) and
p50/p90/p95 are positions within each crop's own range, not temperatures. A model
trained on those and served real °C would degrade **silently**. Every thermal
feature below is therefore expressed in **°C or in kelvin above the crop's own
median**, and ``detect`` passes the same array it already hands the RGB gates.
This is the third time that stretch has invalidated something in this arc; it is
called out here so the fourth is caught by the type of the argument.
"""

import logging
from pathlib import Path
from typing import Optional, Sequence

import numpy as np

logger = logging.getLogger(__name__)

_CKPT_DIR = Path(__file__).resolve().parents[4] / "training" / "solar" / "thermal" / "checkpoints"
#: ⚠️ This and the "reject" row in `_version.py` MUST move together. If the file
#: says 0.2.0 and the registry says 0.1.0, the stamped version is a lie.
_DEFAULT_CKPT = "artifact_rejector-0.3.0-candidate.joblib"

#: Kelvin above the crop's own median at which the "hot region" is cut. Three
#: thresholds, because ground bands and cell hotspots separate at different
#: contrasts and the model is left to weigh them.
_HOT_DELTAS_K = (3.0, 6.0, 10.0)

#: ⚠️ ORDER IS PART OF THE SAVED MODEL. Appending is safe; reordering or removing
#: silently feeds the wrong column to every tree. Locked by a test.
FEATURE_NAMES: tuple[str, ...] = (
    "t_base", "t_p5", "t_p25", "t_p75", "t_p90", "t_p95", "t_p99",
    "t_max", "t_min", "t_iqr", "t_std",
    "h3_frac", "h3_area", "h3_elong", "h3_border", "h3_ncomp", "h3_rad", "h3_fill",
    "h6_frac", "h6_area", "h6_elong", "h6_border", "h6_ncomp", "h6_rad", "h6_fill",
    "h10_frac", "h10_area", "h10_elong", "h10_border", "h10_ncomp", "h10_rad", "h10_fill",
    "t_row_max", "t_col_max", "t_band", "t_centre", "t_lap", "t_grad",
    "r_dirt_all", "r_dirt_centre", "r_dirt_ring", "r_dirt_foot",
    "r_H_med", "r_H_sd", "r_S_med", "r_S_sd", "r_V_med", "r_V_sd",
    "r_dark", "r_bright", "r_tex",
    "rec_base_rel", "rec_delta_t", "rec_conf",
)


def _visible_mapping_identity():
    """Imported lazily: `crop_thumbnails` pulls in cv2 at call time."""
    from ml.inference.solar.thermal.crop_thumbnails import (
        PRE_STAMP_VISIBLE_MAPPING, visible_mapping_code_version,
    )
    return PRE_STAMP_VISIBLE_MAPPING, visible_mapping_code_version


def _thermal_features(t: np.ndarray) -> dict:
    """Physical features from a real-°C crop. No per-crop normalisation."""
    import cv2

    f: dict[str, float] = {}
    h, w = t.shape[:2]
    t = np.asarray(t, dtype=np.float32)
    base = float(np.nanmedian(t))
    f["t_base"] = base
    for p in (5, 25, 75, 90, 95, 99):
        f[f"t_p{p}"] = float(np.nanpercentile(t, p)) - base
    f["t_max"] = float(np.nanmax(t)) - base
    f["t_min"] = base - float(np.nanmin(t))
    f["t_iqr"] = f["t_p75"] - f["t_p25"]
    f["t_std"] = float(np.nanstd(t))

    for dk in _HOT_DELTAS_K:
        tag = f"h{int(dk)}"
        m = (t >= base + dk).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        f[f"{tag}_frac"] = float(m.mean())
        n, lab, st, cen = cv2.connectedComponentsWithStats(m)
        if n < 2:
            f.update({f"{tag}_area": 0.0, f"{tag}_elong": 1.0, f"{tag}_border": 0.0,
                      f"{tag}_ncomp": 0.0, f"{tag}_rad": 0.0, f"{tag}_fill": 0.0})
            continue
        i = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
        x, y, bw, bh, area = st[i]
        comp = (lab == i).astype(np.uint8)
        f[f"{tag}_area"] = area / float(h * w)
        f[f"{tag}_elong"] = max(bw, bh) / max(1.0, min(bw, bh))
        f[f"{tag}_border"] = float(comp[0, :].sum() + comp[-1, :].sum()
                                   + comp[:, 0].sum() + comp[:, -1].sum()) / (2.0 * (h + w))
        f[f"{tag}_ncomp"] = float(n - 1)
        f[f"{tag}_rad"] = float(np.hypot(cen[i][0] - w / 2.0, cen[i][1] - h / 2.0)) \
            / (0.5 * float(np.hypot(w, h)))
        f[f"{tag}_fill"] = area / float(max(1, bw * bh))

    # Band vs blob: an inter-row ground strip runs the width of the crop; a cell
    # hotspot does not. This is the shape distinction the RGB dirt test could not
    # make (AUC 0.624 at best) — see the ceiling memo.
    hot = t >= base + 6.0
    f["t_row_max"] = float(hot.mean(axis=1).max())
    f["t_col_max"] = float(hot.mean(axis=0).max())
    f["t_band"] = max(f["t_row_max"], f["t_col_max"])
    f["t_centre"] = float(hot[h // 4:3 * h // 4, w // 4:3 * w // 4].sum()) / max(1.0, float(hot.sum()))
    f["t_lap"] = float(np.mean(np.abs(cv2.Laplacian(t, cv2.CV_32F))))
    gx = cv2.Sobel(t, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(t, cv2.CV_32F, 0, 1, ksize=3)
    f["t_grad"] = float(np.mean(np.hypot(gx, gy)))
    return f


def _visible_features(bgr: Optional[np.ndarray], bbox: Optional[Sequence[int]]) -> dict:
    """RGB features. All zero/NaN-free when the visible crop is absent — a
    thermal-only card must still score, not crash."""
    import cv2

    from ml.inference.solar.thermal.crop_thumbnails import (
        _GROUND_HUE_MAX, _GROUND_HUE_MIN, _GROUND_SAT_MIN,
        _GROUND_SHADOW_SAT_MIN, _GROUND_SHADOW_VAL_MIN, _GROUND_VAL_MIN,
    )

    names = ("r_dirt_all", "r_dirt_centre", "r_dirt_ring", "r_dirt_foot",
             "r_H_med", "r_H_sd", "r_S_med", "r_S_sd", "r_V_med", "r_V_sd",
             "r_dark", "r_bright", "r_tex")
    if bgr is None:
        return {k: float("nan") for k in names}

    f: dict[str, float] = {}
    h, w = bgr.shape[:2]
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    H, S, V = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    hue = (H >= _GROUND_HUE_MIN) & (H <= _GROUND_HUE_MAX)
    dirt = ((hue & (S >= _GROUND_SAT_MIN) & (V >= _GROUND_VAL_MIN))
            | (hue & (S >= _GROUND_SHADOW_SAT_MIN)
               & (V >= _GROUND_SHADOW_VAL_MIN) & (V < _GROUND_VAL_MIN)))
    f["r_dirt_all"] = float(dirt.mean())
    y0, y1 = int(h * 0.18), int(h * 0.82)
    x0, x1 = int(w * 0.18), int(w * 0.82)
    f["r_dirt_centre"] = float(dirt[y0:y1, x0:x1].mean())
    ring = dirt.astype(np.float32).copy()
    ring[y0:y1, x0:x1] = np.nan
    f["r_dirt_ring"] = float(np.nanmean(ring))
    if bbox is not None and len(bbox) == 4:
        bx0, by0, bx1, by1 = (int(v) for v in bbox)
        reg = dirt[max(0, by0):by1, max(0, bx0):bx1]
        f["r_dirt_foot"] = float(reg.mean()) if reg.size else 0.0
    else:
        f["r_dirt_foot"] = 0.0
    for i, ch in enumerate("HSV"):
        f[f"r_{ch}_med"] = float(np.median(hsv[..., i]))
        f[f"r_{ch}_sd"] = float(hsv[..., i].std())
    f["r_dark"] = float((V < 90).mean())
    f["r_bright"] = float((V > 200).mean())
    f["r_tex"] = float(np.mean(np.abs(cv2.Laplacian(
        cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32), cv2.CV_32F))))
    return f


def extract_features(
    thermal_crop_c: np.ndarray,
    visible_crop_bgr: Optional[np.ndarray],
    defect_bbox_crop_px: Optional[Sequence[int]] = None,
    *,
    baseline_minus_frame_median_c: Optional[float] = None,
    delta_t_c: Optional[float] = None,
    confidence: Optional[float] = None,
) -> np.ndarray:
    """One row in ``FEATURE_NAMES`` order.

    ``thermal_crop_c`` MUST be real °C — see the module docstring. Missing record
    fields become NaN rather than 0.0: the model was trained with NaN for absent
    and 0.0 is a real, different value (a detection exactly at its frame median).
    """
    f = _thermal_features(thermal_crop_c)
    f.update(_visible_features(visible_crop_bgr, defect_bbox_crop_px))
    f["rec_base_rel"] = float(baseline_minus_frame_median_c) \
        if baseline_minus_frame_median_c is not None else float("nan")
    f["rec_delta_t"] = float(delta_t_c) if delta_t_c is not None else float("nan")
    f["rec_conf"] = float(confidence) if confidence is not None else float("nan")
    return np.array([f[k] for k in FEATURE_NAMES], dtype=np.float64)


class ArtifactRejector:
    """Wraps the trained classifier. ``score`` returns P(artifact) in [0, 1]."""

    def __init__(self, model, feature_names: Sequence[str],
                 suppression_threshold: Optional[float] = None,
                 model_version: Optional[str] = None):
        self._model = model
        self._feature_names = tuple(feature_names)
        #: Score at or above which `tnv.suppression` withholds a finding from the
        #: deliverable, or None when the checkpoint carries no measured one.
        #:
        #: 🔴 It lives WITH the model because it is only valid FOR that model: it
        #: is a cutoff on this estimator's score distribution, measured on data
        #: this estimator never saw. Pairing a threshold with a different model -
        #: even one trained on a superset of the same labels - silently changes
        #: what it means, and the error is invisible because suppressed findings
        #: are by definition not shown to anyone.
        self.suppression_threshold = suppression_threshold
        #: Stamped onto every record this instance scores, so a stored score can
        #: be matched back to the model that produced it.
        self.model_version = model_version

    @classmethod
    def from_pretrained(cls, weights_path: Optional[str] = None) -> Optional["ArtifactRejector"]:
        """Load the trained model, or ``None`` when it is absent.

        ⚠️ Deliberately returns ``None`` instead of raising, unlike
        ``ModuleSegmenter.from_pretrained``. The segmenter decides which pixels
        every head sees, so a missing one must stop the run; this only decides
        the ORDER of a review queue, and a run that cannot rank is still a
        correct run. The caller falls back to |ΔT| ordering.
        """
        import joblib

        path = Path(weights_path) if weights_path else _CKPT_DIR / _DEFAULT_CKPT
        if not path.is_file():
            logger.info("artifact_rejector weights not at %s; queue keeps |ΔT| order", path)
            return None
        try:
            blob = joblib.load(path)
            names = tuple(blob["feature_names"])
        except Exception as exc:  # pragma: no cover — corrupt artifact
            logger.warning("artifact_rejector failed to load from %s: %s", path, exc)
            return None
        # 🔴 The checkpoint carries its own model_version. If it disagrees with the
        # FILE it was loaded from, something wrote the blob before a version bump
        # (measured 2026-08-17: filename and registry said 0.2.0, the blob said
        # 0.1.0) and every detection would be stamped with a version that never
        # produced it.
        stamped = str(blob.get("model_version", ""))
        if stamped and stamped not in path.name:
            logger.error(
                "artifact_rejector version drift: %s contains a model stamped %r. "
                "Refusing to score.", path.name, stamped)
            return None
        # 🔴 THE THIRD REFUSAL, and the same defect class as the two above:
        # the column is in the right slot and MEANS something else. 13 of the
        # 54 features are read off the warped RGB crop, and #808/#812/#815
        # moved that crop ~85 visible px -- whole-crop dirt 0.2985 -> 0.0314,
        # dirt at the footprint 0.2489 -> 0.0011, measured on 415 crops. Every
        # existing guard is blind to it: `crop_grid_version` is thermal-only
        # and byte-identical across the change, so the trainer's
        # `stale_crop_grid` check passes, and `usable_scores` compares only the
        # MODEL version, so pre-#812 scores are admitted as current.
        #
        # ⚠️ A checkpoint with NO stamp is treated as pre-#812, never as
        # "matches whatever is running" -- the rule `tnv/verdicts.py` applies
        # to a missing `crop_grid_version`. That is not a technicality: every
        # checkpoint that exists today is unstamped and was in fact trained on
        # the old mapping, so absence is not ambiguity, it is the answer.
        PRE_STAMP_VISIBLE_MAPPING, visible_mapping_code_version = (
            _visible_mapping_identity())
        trained_map = str(blob.get("visible_mapping_code_version")
                          or PRE_STAMP_VISIBLE_MAPPING)
        running_map = visible_mapping_code_version()
        stale_map = trained_map != running_map
        if stale_map:
            # ⚠️ WARNS AND SCORES ANYWAY -- and that is a MEASURED decision,
            # taken 2026-09-05 after the first cut of this guard refused.
            #
            # Refusing is the safe DIRECTION, and it is what the two guards
            # above do. What changed the call is the magnitude. Measured over
            # 1,336 detections on 189 frames, both mappings, identical thermal
            # crops and record fields:
            #
            #   dropping ALL 13 RGB features costs   0.004-0.009 AUC
            #        (0.9637 -> 0.9548; the 41 thermal+record features already
            #         carry the information)
            #   decisions that flip at the threshold  4.4%  (33 up, 26 down)
            #   net change in suppressed rate        +0.5 pp, 95% CI [-0.7, +1.7]
            #   discrimination on labelled rows      0.9679 -> 0.9649
            #
            # Flips concentrate 0.02-0.05 from the threshold and net to zero.
            # Against that, refusing removes a gate that suppresses ~68% of
            # detections AND reverts the review queue to |dT| order, which the
            # 500 block-087 adjudications measured as ANTI-predictive (AUC
            # 0.337). And the replacement cannot exist yet: a retrained
            # checkpoint gets no `suppression_threshold` until the evaluation
            # holdout has a non-empty adjudicated prefix, which is owner time,
            # not compute. "Inert" would not have been a short state.
            #
            # 🔑 So the guard reports instead of refusing, and the report is
            # not only a log line: `visible_mapping_stale` is on the instance
            # and every record carries its own `visible_mapping_version`, so
            # which mapping produced any given score stays recoverable. ⛔ The
            # TRAINER keeps its hard gate -- a corpus that MIXES two mappings
            # is a different thing from a model served one it did not train
            # on, and it is genuinely untrainable.
            logger.error(
                "artifact_rejector visible-mapping STALE: checkpoint trained "
                "under %s, this code produces %s. Scoring anyway (measured: "
                "the 13 RGB features carry 0.004-0.009 AUC and threshold "
                "decisions move 4.4%%, netting zero), but every score from "
                "this model is on a distribution it did not see. Retrain to "
                "0.4.0 on post-#812 crops -- blocked on a non-empty holdout "
                "prefix, not on compute.",
                trained_map, running_map)
        if names != FEATURE_NAMES:
            # 🔴 A silent column mismatch would feed every tree the wrong feature
            # and still return confident scores.
            logger.error(
                "artifact_rejector feature mismatch: checkpoint has %d features, code "
                "expects %d. Refusing to score.", len(names), len(FEATURE_NAMES))
            return None
        out = cls(blob["model"], names, blob.get("suppression_threshold"),
                  stamped or None)
        #: True when this model was trained under a different thermal->visible
        #: mapping than the running code. Exposed rather than only logged: a
        #: caller that wants to state the caveat in a coverage line needs to be
        #: able to ASK, and a log line is not askable.
        out.visible_mapping_stale = stale_map
        return out

    def score(self, features: np.ndarray) -> Optional[float]:
        """P(artifact). ``None`` on a wrong-width row or any inference error —
        never a default, because 0.0 means 'certainly a real defect'."""
        try:
            x = np.asarray(features, dtype=np.float64).reshape(1, -1)
            if x.shape[1] != len(self._feature_names):
                return None
            return float(self._model.predict_proba(x)[0, 1])
        except Exception as exc:  # pragma: no cover — best-effort
            logger.warning("artifact_rejector scoring failed: %s", exc)
            return None


__all__ = ["ArtifactRejector", "FEATURE_NAMES", "extract_features"]
