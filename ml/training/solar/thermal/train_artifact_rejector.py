from __future__ import annotations

"""Train the artifact rejector from operator adjudications.

    python ml/training/solar/thermal/train_artifact_rejector.py         <site_dir> <celsius_crop_dir> <frame_panel_median_json>

🔑 Features come from ``ArtifactRejector.extract_features`` — the SAME function
inference calls. There is no second implementation to drift, which is the failure
this arc has already paid for twice (the p2–p98 stretch invalidating a
measurement, then invalidating a trained model).

🔴 ``<celsius_crop_dir>`` holds real-°C module crops as ``<detection_id>.npy``,
regenerated from the source frames. The saved ``*_thermal.png`` thumbnails are
NOT a substitute: their per-crop p2–p98 stretch makes p99/p100 constant (sd 0.0
across 400 crops) and turns every percentile into a within-crop position rather
than a temperature.

⚠️ Those arrays derive from confidential customer imagery (ADR-0032) and must
stay outside the repo.

🔴 ``<frame_panel_median_json>`` maps ``source_frame_name -> median(temp[mask>0])``
— the frame panel median ``detect`` itself feeds the rejector. It is REQUIRED,
and a frame missing from it yields NaN rather than a substitute, because the
obvious substitute is the one this argument exists to prevent: the first version
of this script used the median of per-module BASELINES instead, which differs by
mean -0.29 K with sd 0.94 K against a feature whose entire signal is the 1.4 K
gap between real and ground. Small bias, scatter two-thirds of the signal, and
invisible — train and serve would simply have meant different things by the same
feature.

Validation is GROUPED BY SOURCE FRAME. Detections in one frame share lighting,
row geometry and segmenter behaviour, so a detection-level split leaks. A
label-permutation run is reported beside the real one: if the permuted AUC is not
~0.5, the split is not doing its job and the headline number means nothing.
"""

import collections
import json
import logging
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT))

logger = logging.getLogger(__name__)

#: Written into the checkpoint and into the model card.
MODEL_VERSION = "artifact_rejector-0.2.0-candidate"


def _label(rec: dict):
    """1 = artifact, 0 = real defect, None = unusable.

    ``reflection_artifact`` is a CONFIRMED verdict whose config entry reads
    "(FALSE POSITIVE)" with ``severity = "Reject"`` — so it is an artifact for
    training, whatever the verdict field says.
    """
    if rec.get("verdict") == "unsure":
        return None
    if rec.get("verdict") == "confirmed" and rec.get("verdict_class") != "reflection_artifact":
        return 0
    if rec.get("verdict") in ("confirmed", "rejected"):
        return 1
    return None


def build_dataset(site_dir: Path, crop_dir: Path, frame_panel_median: dict):
    import cv2

    from ml.inference.solar.thermal.models.artifact_rejector import extract_features

    dets = {d["detection_id"]: d for d in
            json.loads((site_dir / "analysis/solar_detections.json").read_text(encoding="utf-8"))}
    adj = json.loads((site_dir / "review_queue/adjudications.json").read_text(encoding="utf-8"))["adjudications"]

    # 🔴 NOT derived from the detections here. See the module docstring: the
    # median of per-module baselines is a DIFFERENT quantity from the frame panel
    # median production uses, and substituting it reintroduces the skew silently.
    frame_median = frame_panel_median

    X, Y, G, ids, skipped = [], [], [], [], collections.Counter()
    for did, rec in adj.items():
        y = _label(rec)
        if y is None:
            skipped["unusable_verdict"] += 1; continue
        d = dets.get(did)
        if d is None:
            skipped["no_detection_record"] += 1; continue
        cf = crop_dir / f"{did}.npy"
        if not cf.is_file():
            skipped["no_celsius_crop"] += 1; continue
        vis = None
        if d.get("rgb_thumbnail"):
            vis = cv2.imread(str(site_dir / "analysis" / d["rgb_thumbnail"]))
        fn = d.get("source_frame_name")
        b = d.get("baseline_temp_c")
        rel = (b - frame_median[fn]) if (b is not None and fn in frame_median) else None
        if rel is None:
            skipped["no_frame_panel_median"] += 1
        X.append(extract_features(
            np.load(cf), vis, d.get("defect_bbox_crop_px"),
            baseline_minus_frame_median_c=rel,
            delta_t_c=d.get("delta_t_c"),
            confidence=d.get("confidence"),
        ))
        Y.append(y); G.append(fn or did); ids.append(did)
    return np.array(X), np.array(Y), np.array(G), ids, skipped


def main(argv):
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if len(argv) < 4:
        print(__doc__)
        return 2
    site_dir, crop_dir, medians_path = Path(argv[1]), Path(argv[2]), Path(argv[3])
    frame_panel_median = {
        k: float(v) for k, v in
        json.loads(medians_path.read_text(encoding="utf-8")).items() if v is not None
    }
    print(f"frame panel medians: {len(frame_panel_median)} frames")

    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import StratifiedGroupKFold

    from ml.inference.solar.thermal.models.artifact_rejector import FEATURE_NAMES

    X, Y, G, ids, skipped = build_dataset(site_dir, crop_dir, frame_panel_median)
    if len(Y) < 50 or len(set(Y)) < 2:
        print(f"not enough usable labels: n={len(Y)}  skipped={dict(skipped)}")
        return 1
    print(f"n={len(Y)}  artifacts={int(Y.sum())}  real={int((Y == 0).sum())}  "
          f"frames={len(set(G))}  features={X.shape[1]}  skipped={dict(skipped)}")

    def make():
        return HistGradientBoostingClassifier(
            max_depth=3, max_iter=300, learning_rate=0.06, l2_regularization=1.0,
            class_weight="balanced", random_state=0)

    def cv(seed, labels):
        oof = np.zeros(len(labels))
        for tr, te in StratifiedGroupKFold(5, shuffle=True, random_state=seed).split(X, labels, G):
            m = make(); m.fit(X[tr], labels[tr]); oof[te] = m.predict_proba(X[te])[:, 1]
        return roc_auc_score(labels, oof), oof

    aucs = [cv(s, Y)[0] for s in range(8)]
    rng = np.random.default_rng(0)
    perm = [cv(s, rng.permutation(Y))[0] for s in range(4)]
    print(f"\nframe-grouped CV AUC: mean {np.mean(aucs):.3f}  sd {np.std(aucs):.3f}")
    print(f"label-permuted control: {np.mean(perm):.3f}   <- must be ~0.500")

    _, oof = cv(0, Y)
    real, art = oof[Y == 0], oof[Y == 1]
    print(f"\n{'real lost':>10} {'artifacts caught':>18} {'precision':>16}")
    base = (Y == 0).mean()
    for pct in (0.02, 0.05, 0.10):
        thr = float(np.quantile(real, 1 - pct))
        kr, ka = int((real < thr).sum()), int((art < thr).sum())
        print(f"{pct*100:9.0f}% {np.mean(art >= thr)*100:17.1f}% "
              f"{base*100:7.1f}% -> {kr/max(1, kr+ka)*100:.1f}%")

    model = make().fit(X, Y)
    out = REPO_ROOT / "ml/training/solar/thermal/checkpoints" / f"{MODEL_VERSION}.joblib"
    out.parent.mkdir(parents=True, exist_ok=True)
    import joblib
    joblib.dump({"model": model, "feature_names": list(FEATURE_NAMES),
                 "model_version": MODEL_VERSION, "n_train": int(len(Y)),
                 "cv_auc_mean": float(np.mean(aucs)), "cv_auc_sd": float(np.std(aucs)),
                 "permuted_auc": float(np.mean(perm))}, out)
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
