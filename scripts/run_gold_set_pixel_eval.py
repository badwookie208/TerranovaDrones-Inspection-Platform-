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

from ml.eval.solar.thermal.gold_set_pixel_eval import (  # noqa: E402
    measures_recall_only,
    run,
)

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


#: Which pipeline component each ``--detector`` IS, for the gold set's
#: ``accountable_detector`` map. Both per-module heads here are the crop-to-module
#: path; the uniform-warm pass is a separate component with no scorer yet, so a
#: gold set's ``uniform_anomaly`` classes stay unscored (and are reported as such)
#: rather than being charged to whichever head happens to be running.
_DETECTOR_COMPONENT = {
    "seg-head": "hotspot_unet",
    "classifier": "hotspot_unet",
    "anomaly": None,
}


def _run_uniform(a) -> int:
    """``--detector uniform``: score the uniform-warm pass over a whole flight."""
    from ml.eval.solar.thermal.uniform_gold_set_eval import run_uniform, write_report

    report = run_uniform(
        a.frames_dir, a.gt_dir, verify_sha256=not a.no_verify_sha256)
    out_path = a.out or (a.gt_dir / "uniform_eval_report.json")
    write_report(report, out_path)

    print(f"\n{'='*72}")
    print(f"GOLD-SET PIXEL EVAL: uniform  ({report['gold_set']})")
    print(f"{'='*72}")
    print(f"  flight frames:     {report['n_flight_frames']} "
          f"({report['n_frames_with_modules']} yielded modules)")
    print(f"  observations:      {report['n_module_observations']}")
    print(f"  labelled frames:   {report['n_frames_scored']}"
          + (f"  MISSING {report['n_frames_missing']}"
             if report['n_frames_missing'] else ""))
    print(f"  accountable for:   {', '.join(report['accountable_classes']) or 'nothing'}")
    if measures_recall_only(report):
        print(f"\n  ⚠️  {report['stratum_measures']}")
    # The flag rate is printed BESIDE the recall, never below it: a recall read
    # without it invites an assumption of competence that was not measured.
    print(f"\n  {'excess_k':>9}{'recall':>18}{'flag-rate':>11}"
          f"{'on CLEAN frames':>17}{'anomalies':>11}   per-class (matched/gt)")
    for row in report["per_excess_k"]:
        acc = row["accountable"]
        rec = (f"{100*acc['recall']:.1f}% ({acc['matched']}/{acc['gt']})"
               if acc["gt"] else "—")
        rc = row["recall_by_class"]
        rc_str = "  ".join(f"{c[:5]} {rc[c]['matched']}/{rc[c]['gt']}"
                           for c in report["class_vocabulary"] if rc[c]["gt"])
        mark = " *" if row["is_shipped_default"] else "  "
        fr = row["flag_rate"]["all_labelled_frames"]["flag_rate"]
        clean = row["flag_rate"]["clean_frames"]
        fr_s = f"{100*fr:.1f}%" if fr is not None else "—"
        clean_s = (f"{100*clean['flag_rate']:.1f}% ({clean['n_flagged']}/"
                   f"{clean['n_modules_examined']})"
                   if clean["flag_rate"] is not None else "no clean frames")
        print(f"  {row['excess_k']:>8.1f}{mark}{rec:>17}{fr_s:>11}{clean_s:>17}"
              f"{row['n_anomalies_reported']:>11}   {rc_str}")
    print("  * shipped default (uniform_anomaly.DEFAULT_EXCESS_K)")
    if report["per_excess_k"] and not report["per_excess_k"][0][
            "flag_rate"]["clean_frames"]["n_frames"]:
        print("  ⚠️  No clean frames in this stratum — the flag rate has no "
              "false-positive interpretation here.")
    print(f"\n  wrote {out_path}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--frames-dir", required=True, type=Path,
                    help="Operator-supplied confidential _T.JPG frames (never committed).")
    ap.add_argument("--gt-dir", type=Path, default=_DEFAULT_GT_DIR)
    ap.add_argument("--detector", required=True,
                    choices=("seg-head", "classifier", "anomaly", "uniform"))
    ap.add_argument("--weights", type=Path, default=None,
                    help="Override checkpoint (classifier / anomaly).")
    ap.add_argument("--out", type=Path, default=None,
                    help="eval_report.json path (default: <gt-dir>/eval_report.json).")
    ap.add_argument("--no-verify-sha256", action="store_true",
                    help="Skip the frame-hash integrity check.")
    ap.add_argument("--component", default=None,
                    help="Pipeline component this scorer IS, matched against the "
                         "gold set's accountable_detector map (default: seg-head "
                         "/ classifier -> hotspot_unet, anomaly -> none).")
    a = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if not a.frames_dir.is_dir():
        print(f"frames dir not found: {a.frames_dir}", file=sys.stderr)
        return 2
    if not (a.gt_dir / "MANIFEST.json").exists():
        print(f"gold-set MANIFEST.json not found in {a.gt_dir}; run "
              f"scripts/adapt_labelme_gold_set.py first", file=sys.stderr)
        return 2

    if a.detector == "uniform":
        # Not a ModuleScorer and cannot be one: its baseline is temporal and its
        # decision is made on clusters, so it runs the WHOLE flight rather than
        # the labelled frames. Separate entry point, same report conventions.
        return _run_uniform(a)

    scorer, thresholds = _build_scorer(a.detector, a.weights)
    report = run(
        a.frames_dir,
        a.gt_dir,
        scorer,
        thresholds=thresholds,
        detector_label=a.detector,
        verify_sha256=not a.no_verify_sha256,
        component=a.component or _DETECTOR_COMPONENT.get(a.detector),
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
    # Classes come from the gold set, not a hard-coded list: block 072 labels
    # deadstring/reversepolarity, and printing R1's trio showed "0/0" three times
    # while the classes actually present went unreported.
    vocab = report.get("class_vocabulary") or ("single_cell", "multi_cell", "diode")
    # A stratum selected for containing faults has no verified-clean frames, so
    # there is nowhere a false positive could have been observed. Its "precision"
    # measures the frame picker. Print a dash rather than a number that will be
    # quoted later by someone who did not read the manifest.
    recall_only = measures_recall_only(report)
    if recall_only:
        print(f"\n  ⚠️  {report['stratum_measures']}")
    for row in report["per_threshold"]:
        rc = row["recall_by_class"]
        rc_str = "  ".join(
            f"{c[:5]} {rc[c]['matched']}/{rc[c]['gt']}"
            for c in vocab if rc[c]["gt"])
        # Precision is UNDEFINED when nothing was predicted. The metric returns
        # 1.0 there by the vacuous-truth convention (no predictions => no false
        # positives), which is defensible arithmetic and actively misleading in
        # a table: a detector that fired nothing reads as "100.0% precision"
        # sitting next to "0.0% recall". Print a dash instead — this eval exists
        # because numbers about this detector have lied before.
        prec = (f"{100*row['precision']:>7.1f}%"
                if row["n_flagged"] and not recall_only else f"{'—':>8}")
        print(f"  {row['threshold']:>6.2f}{prec}"
              f"{100*row['recall']:>7.1f}%{row['n_flagged']:>7}   {rc_str}   "
              f"{row['dets_on_clean_frames']}/{row['dets_on_defect_frames']}")

    # The number to quote. The table above charges the detector for every
    # labelled polygon, including non-defect probes and classes another
    # component owns — a floor, not its score.
    acc = report["per_threshold"][0].get("accountable") if report["per_threshold"] else None
    if acc:
        unowned = [c for c in vocab
                   if c not in acc["classes"]
                   and c not in report.get("non_defect_classes", [])]
        print(f"\n  ACCOUNTABLE — {acc['component']} on {', '.join(acc['classes']) or 'nothing'}")
        for row in report["per_threshold"]:
            r = row["accountable"]
            ps = (f"{100*r['precision_strict']:.1f}%"
                  if r["precision_strict"] is not None and not recall_only else "—")
            pa = (f"{100*r['precision_any_real_defect']:.1f}%"
                  if r["precision_any_real_defect"] is not None and not recall_only
                  else "—")
            rec = f"{100*r['recall']:.1f}% ({r['matched']}/{r['gt']})" if r["gt"] else "—"
            print(f"    thr {row['threshold']:.2f}   recall {rec:>18}   "
                  f"precision {ps:>6} strict / {pa:>6} any-real-defect   "
                  f"{r['flags_on_unmarked_area']} flags on unmarked area")
        if unowned:
            n_unowned = sum(report["per_threshold"][0]["recall_by_class"][c]["gt"]
                            for c in unowned)
            print(f"    ⚠️  {n_unowned} labelled polygon(s) in {', '.join(unowned)} are "
                  f"NOT scored here — no scorer exists for their component.")
    print(f"\n  wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
