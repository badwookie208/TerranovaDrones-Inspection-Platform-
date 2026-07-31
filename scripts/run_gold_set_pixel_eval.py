"""Driver for the pixel-space gold-set eval (``ml.eval.solar.thermal.gold_set_pixel_eval``).

Scores one detector against the committed R1 Permian gold set and writes an
``eval_report.json``. The gold set is the arbiter: in-distribution metrics have
lied about this detector repeatedly (see the gold-set README), so a number is
only trustworthy once it comes from a run of THIS harness against the
hand-labelled ground truth.

The three detectors differ only in the **per-module decision** — the harness owns
everything upstream (extract -> segment -> module crops). Each ``--detector``
here builds the matching scorer:

* ``seg-head``    — HotspotUNet crop-to-module head via ``detect._gated_module_verdict``
                    (classify + single-cell floor + reflection + ground gates);
                    score = the surviving verdict's confidence, ``None`` if it did
                    not fire OR was gated out. This is the production path, gates and all.
* ``classifier``  — DefectClassifier; score = softmax confidence when the argmax
                    is a defect class, ``None`` when it is ``healthy``.
* ``anomaly``     — one-class recon-error score (needs ``--weights`` for the AE).

Frames are confidential operator-supplied ``_T.JPG`` files (ADR-0032) and are
NEVER committed; pass ``--frames-dir`` at run time.

Usage
-----
    python scripts/run_gold_set_pixel_eval.py \
        --frames-dir "G:/tests/7-14-2026/DCIM/DJI_202607141238_005_Create-Area-Route8" \
        --detector seg-head
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from ml.eval.solar.thermal.gold_set_pixel_eval import run  # noqa: E402

_DEFAULT_GT_DIR = (
    REPO_ROOT / "ml" / "eval" / "solar" / "thermal"
    / "gold_sets" / "permian_r1_2026_07"
)


def _seg_head_scorer():
    """HotspotUNet crop-to-module verdict -> confidence, running the SHIPPED gates.

    Routes through ``detect._gated_module_verdict`` — the exact per-module keep/drop
    decision ``_detect_per_module`` runs in production (classify + single-cell ΔT
    floor + reflection + ground gates). Score is the surviving verdict's confidence;
    ``None`` means the head returned nothing OR the module was gated out (so it never
    fires at any threshold). This is why the harness now passes ``vis_crop``: the
    reflection/ground gates need the visible frame. Before this the scorer called
    ``_classify_module`` directly and skipped every gate — a pre-gate number that
    over-counted single-cell recall the shipped floor drops (fidelity gap C4).
    """
    from ml.inference.solar.thermal.models.hotspot_unet import HotspotUNet
    from ml.inference.solar.thermal.detect import _gated_module_verdict

    head = HotspotUNet.from_pretrained()
    # Provenance only tags emitted records; the verdict confidence is model-
    # derived and independent of it, so a minimal stub reproduces the numbers.
    provenance: dict = {}

    def scorer(crop_arr, vis_crop):
        verdict, reason = _gated_module_verdict(
            head,
            crop_arr,
            vis_crop,
            provenance,
            tenant_id="eval",
            mission_id="r1",
            site_id="permian-gold",
            model_version="hotspot_unet-0.4.0-candidate",
            source_type="rjpeg_frame",
        )
        return float(verdict.confidence) if reason == "kept" else None

    return scorer, (0.0, 0.3, 0.4, 0.5)


def _classifier_scorer(weights: Optional[Path]):
    """DefectClassifier -> confidence when the argmax is a defect, else ``None``."""
    from ml.inference.solar.thermal.models.defect_classifier import DefectClassifier

    clf = DefectClassifier.from_pretrained(
        weights_path=str(weights) if weights else None
    )

    def scorer(crop_arr, vis_crop):  # vis_crop unused: classifier is thermal-only
        result = clf.classify(crop_arr)
        return float(result["confidence"]) if result["is_defect"] else None

    return scorer, (0.0, 0.5, 0.7, 0.9)


def _anomaly_scorer(weights: Path):
    """One-class autoencoder recon-error score (localized p99), higher = worse.

    The AE is trained on healthy modules; a defect reconstructs poorly. Weights
    are scratch artefacts (never committed), so ``--weights`` is required. Never
    returns ``None`` — every module gets a continuous score, swept by threshold.
    """
    import numpy as np
    import torch
    import torch.nn as nn

    from ml.inference.solar.thermal.models.defect_classifier import DefectClassifier

    class _AE(nn.Module):
        def __init__(self, ch: int = 16, z: int = 64) -> None:
            super().__init__()

            def down(a, b):
                return nn.Sequential(
                    nn.Conv2d(a, b, 4, 2, 1), nn.BatchNorm2d(b), nn.ReLU(True))

            def up(a, b):
                return nn.Sequential(
                    nn.ConvTranspose2d(a, b, 4, 2, 1), nn.BatchNorm2d(b), nn.ReLU(True))

            self.enc = nn.Sequential(
                down(1, ch), down(ch, ch * 2), down(ch * 2, ch * 4),
                down(ch * 4, z), down(z, z))
            self.dec = nn.Sequential(
                up(z, z), up(z, ch * 4), up(ch * 4, ch * 2), up(ch * 2, ch),
                nn.ConvTranspose2d(ch, 1, 4, 2, 1))

        def forward(self, x):
            return self.dec(self.enc(x))

    ae = _AE()
    state = torch.load(str(weights), weights_only=True, map_location="cpu")
    ae.load_state_dict(state["model_state_dict"])
    ae.eval()

    def scorer(crop_arr, vis_crop):  # vis_crop unused: AE is thermal-only
        normed = DefectClassifier.normalise(crop_arr)
        with torch.no_grad():
            t = torch.from_numpy(normed).float().unsqueeze(0).unsqueeze(0)
            err = (ae(t)[0, 0].numpy() - normed) ** 2
        return float(np.percentile(err, 99))

    # Recon error is open-ended; sweep a few representative cut points.
    return scorer, (0.0, 0.05, 0.1, 0.2)


def _build_scorer(detector: str, weights: Optional[Path]):
    if detector == "seg-head":
        return _seg_head_scorer()
    if detector == "classifier":
        return _classifier_scorer(weights)
    if detector == "anomaly":
        if weights is None:
            raise SystemExit(
                "--detector anomaly requires --weights (the one-class AE "
                "checkpoint; it is a scratch artefact, never committed)."
            )
        return _anomaly_scorer(weights)
    raise SystemExit(f"unknown detector: {detector!r}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--frames-dir", required=True, type=Path,
                    help="Operator-supplied confidential _T.JPG frames (never committed).")
    ap.add_argument("--gt-dir", type=Path, default=_DEFAULT_GT_DIR)
    ap.add_argument("--detector", required=True,
                    choices=("seg-head", "classifier", "anomaly"))
    ap.add_argument("--weights", type=Path, default=None,
                    help="Override checkpoint (classifier / anomaly).")
    ap.add_argument("--out", type=Path, default=None,
                    help="eval_report.json path (default: <gt-dir>/eval_report.json).")
    ap.add_argument("--no-verify-sha256", action="store_true",
                    help="Skip the frame-hash integrity check.")
    a = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if not a.frames_dir.is_dir():
        print(f"frames dir not found: {a.frames_dir}", file=sys.stderr)
        return 2
    if not (a.gt_dir / "MANIFEST.json").exists():
        print(f"gold-set MANIFEST.json not found in {a.gt_dir}; run "
              f"scripts/adapt_labelme_gold_set.py first", file=sys.stderr)
        return 2

    scorer, thresholds = _build_scorer(a.detector, a.weights)
    report = run(
        a.frames_dir,
        a.gt_dir,
        scorer,
        thresholds=thresholds,
        detector_label=a.detector,
        verify_sha256=not a.no_verify_sha256,
    )

    out_path = a.out or (a.gt_dir / "eval_report.json")
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"\n{'='*72}")
    print(f"GOLD-SET PIXEL EVAL: {a.detector}  ({report['gold_set']})")
    print(f"{'='*72}")
    print(f"  frames scored:     {report['n_frames_scored']} "
          f"({report['n_defect_frames']} defect, {report['n_clean_frames']} clean)"
          + (f"  MISSING {report['n_frames_missing']}"
             if report['n_frames_missing'] else ""))
    print(f"  modules segmented: {report['total_modules_segmented']}")
    print(f"  GT defects:        {report['n_gt_defects']}")
    fr = report["flag_rate_at_min_threshold"]
    print(f"  flag-rate @min:    {100*fr:.1f}%" if fr is not None else
          "  flag-rate @min:    n/a")
    print(f"\n  {'thr':>6}{'prec':>8}{'recall':>8}{'flag':>7}   "
          f"recall-by-class (matched/gt)     clean/defect dets")
    for row in report["per_threshold"]:
        rc = row["recall_by_class"]
        rc_str = "  ".join(
            f"{c[:5]} {rc[c]['matched']}/{rc[c]['gt']}" for c in
            ("single_cell", "multi_cell", "diode"))
        # Precision is UNDEFINED when nothing was predicted. The metric returns
        # 1.0 there by the vacuous-truth convention (no predictions => no false
        # positives), which is defensible arithmetic and actively misleading in
        # a table: a detector that fired nothing reads as "100.0% precision"
        # sitting next to "0.0% recall". Print a dash instead — this eval exists
        # because numbers about this detector have lied before.
        prec = (f"{100*row['precision']:>7.1f}%" if row["n_flagged"]
                else f"{'—':>8}")
        print(f"  {row['threshold']:>6.2f}{prec}"
              f"{100*row['recall']:>7.1f}%{row['n_flagged']:>7}   {rc_str}   "
              f"{row['dets_on_clean_frames']}/{row['dets_on_defect_frames']}")
    print(f"\n  wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
