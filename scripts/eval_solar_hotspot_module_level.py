"""
Evaluate HotspotUNet on IRSAD held-out val **through ``predict()``**, scored in
the unit the product actually consumes: **one verdict per module**.

Why this script exists
----------------------
``hotspot_unet``'s model card reports
``pixel_micro_metrics_positive_classes_only.f1 = 0.734``. Two things are wrong
with that number as a safety property, and both were load-bearing:

1. **``positive_classes_only``** — it is computed only over chips that already
   contain a defect. **It cannot see a false positive on a healthy module by
   construction.** The companion ``negative_classes_false_positive_rate`` is
   reported but is a **pixel** rate (4.07%), which reads as reassuring until you
   notice that 4% of a 256x256 chip is ~2,600 pixels against a decision rule of
   ``region.area >= HOTSPOT_MIN_PIXELS`` where ``HOTSPOT_MIN_PIXELS = 4``.
2. **It was measured through the TRAINER's input transform, not the served one.**
   Until 2026-07-16 the trainer mean-subtracted while ``predict`` divided by a
   robust sigma. The card's 4.07% reproduces on the as-trained arm (3.65%) and
   not the as-served arm (0.68%) — so every published number described a pipeline
   production never ran.

The platform does not ship pixels. ``ml/inference/solar/thermal/detect.py``
crops each module and asks one question — *does this module have a defect?* —
and the answer is "did ``predict`` return any detection". **That** is what this
measures, by calling ``predict`` itself rather than reimplementing its
preprocessing (reimplementing it is exactly the bug above, and it bit twice: a
first pass at this analysis fed ``forward()`` the raw array, saturating the model
and manufacturing a "fires on everything" result that was pure harness artifact).

What it reports
---------------
Per-module precision / recall / F1 against the **fire-on-everything baseline**.
That baseline is the honest floor: a detector that says "defect" to every module
scores precision = the base rate and recall = 100%. A model that cannot beat it
carries no information, and its F1 can still look respectable (47.7% at IRSAD's
31.3% base rate) — which is why the baseline is printed next to every result.

Run::

    python scripts/eval_solar_hotspot_module_level.py
    python scripts/eval_solar_hotspot_module_level.py --checkpoint <path> --limit 200
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.solar.thermal.models.hotspot_unet import HotspotUNet  # noqa: E402

DATA_ROOT = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "data" / "irsad_v1"
CKPT_DIR = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"

#: predict() drops any component it cannot project, so it needs a spatial context
#: to return anything at all. An identity transform keeps every detection alive;
#: the geometry it produces is meaningless here and is never read — we count
#: detections, not places. (detect.py does the same thing for the same reason and
#: contains the resulting nonsense inside a scalars-only verdict type.)
_IDENTITY_GT = (0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
_IDENTITY_CRS = "EPSG:4326"

#: IRSAD chips are one module resized to 256x256. A 400 W module is ~2.28 x 1.13 m,
#: and area scales as the product of the axes, so this is the GSD that makes
#: predict's area-based pattern hint correct. It does not affect the verdict.
_MODULE_GSD = float(np.sqrt(2.28 * 1.13) / 256)


def _module_verdict(model: HotspotUNet, image: np.ndarray) -> bool:
    """Does ``predict`` call this module defective? The product's actual question."""
    dets = model.predict(
        image.astype(np.float32),
        _IDENTITY_GT,
        _IDENTITY_CRS,
        _MODULE_GSD,
        {},
        tenant_id="eval",
        mission_id="eval",
        site_id="eval",
        model_version="eval",
        source_type="rjpeg_frame",
    )
    return bool(dets)


def _score(model: HotspotUNet, tiles: list[Path], *, quiet: bool = False) -> dict:
    """One verdict per module, then precision/recall/F1 in that unit."""
    y = np.zeros(len(tiles), dtype=bool)      # chip has a defect
    p = np.zeros(len(tiles), dtype=bool)      # predict() says defect
    for i, t in enumerate(tiles):
        with np.load(t) as b:
            image, mask = b["image"], b["mask"]
        y[i] = mask.sum() > 0
        p[i] = _module_verdict(model, image)
        if not quiet and (i + 1) % 200 == 0:
            print(f"  ...{i+1}/{len(tiles)}", flush=True)

    tp = int((p & y).sum()); fp = int((p & ~y).sum())
    fn = int((~p & y).sum()); tn = int((~p & ~y).sum())
    prec = tp / (tp + fp) if tp + fp else float("nan")
    rec = tp / (tp + fn) if tp + fn else float("nan")
    f1 = 2 * prec * rec / (prec + rec) if tp and (prec + rec) else 0.0
    base = float(y.mean())
    return {
        "n_modules": len(tiles),
        "n_defective": int(y.sum()),
        "n_healthy": int((~y).sum()),
        "base_rate": base,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "module_precision": prec,
        "module_recall": rec,
        "module_f1": f1,
        "fires_on_healthy_rate": fp / max(int((~y).sum()), 1),
        "fire_on_everything_baseline": {
            "precision": base, "recall": 1.0, "f1": 2 * base / (base + 1.0),
            "note": "a detector with no information scores exactly this",
        },
        "beats_baseline_f1": bool(f1 > 2 * base / (base + 1.0)),
    }


def _sweep_epochs(paths: list[Path], tiles: list[Path], out) -> int:
    """Score EVERY epoch in the product's unit.

    The training driver selects its candidate by lowest ``val_loss`` — and
    ``val_loss`` IS focal-Tversky at alpha=0.7/beta=0.3, an objective that
    deliberately prices a false negative ~2.3x a false positive. The selection
    criterion is therefore recall-biased by construction: it can prefer an epoch
    with materially worse module-level precision and label it "best". Selecting
    on a proxy is only safe when the proxy tracks what you care about, and this
    one demonstrably does not — epoch 0 scored pixel precision 0.604 while epoch
    2, with a BETTER val_loss, scored 0.385.

    Scoring every epoch costs a few CPU-minutes and removes the guess.
    """
    rows = []
    base_f1 = None
    print(f"\n{'epoch':>7s} {'precision':>10s} {'recall':>8s} {'F1':>7s} "
          f"{'fires_healthy':>14s}  {'vs baseline':>12s}")
    print("-" * 68)
    for path in paths:
        model = HotspotUNet.from_pretrained(str(path))
        model.eval()
        m = _score(model, tiles, quiet=True)
        base_f1 = m["fire_on_everything_baseline"]["f1"]
        rows.append({"checkpoint": str(path), "label": path.stem, **m})
        print(f"{path.stem[-4:]:>7s} {100*m['module_precision']:>9.1f}% "
              f"{100*m['module_recall']:>7.1f}% {100*m['module_f1']:>6.1f}% "
              f"{100*m['fires_on_healthy_rate']:>13.1f}%  "
              f"{'BEATS' if m['beats_baseline_f1'] else 'below':>12s}", flush=True)
    if base_f1 is not None:
        print(f"\n  fire-on-everything baseline: F1 {100*base_f1:.1f}% "
              f"(precision = base rate {100*rows[0]['base_rate']:.1f}%, recall 100%)")
    best = max(rows, key=lambda r: r["module_f1"])
    print(f"  best module-level F1: {best['label']} -> {100*best['module_f1']:.1f}% "
          f"(precision {100*best['module_precision']:.1f}%)")
    if out:
        out.write_text(json.dumps({
            "unit": "module (one verdict per chip, via predict())",
            "measured_through": "HotspotUNet.predict",
            "why_every_epoch": (
                "the driver selects by val_loss, which IS the recall-biased "
                "focal-Tversky objective; that proxy does not track module-level "
                "precision, so the selection is not trustworthy on its own"
            ),
            "epochs": rows,
            "best_by_module_f1": best["label"],
        }, indent=2), encoding="utf-8")
        print(f"\n  wrote {out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoint", type=Path, default=None,
                    help="defaults to HotspotUNet.from_pretrained()'s checkpoint")
    ap.add_argument("--split", default="val")
    ap.add_argument("--limit", type=int, default=0, help="0 = all tiles")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--epoch-glob", default=None,
                    help="e.g. irsad_epoch_*.pt - score EVERY epoch, not just "
                         "the one the driver picked by val_loss")
    a = ap.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    split_dir = DATA_ROOT / a.split
    tiles = sorted(split_dir.glob("tile_*.npz"))
    if not tiles:
        print(f"no tiles in {split_dir}", file=sys.stderr)
        return 2
    if a.limit:
        tiles = tiles[: a.limit]

    if a.epoch_glob:
        paths = sorted(CKPT_DIR.glob(a.epoch_glob))
        if not paths:
            print(f"no checkpoints matching {a.epoch_glob} in {CKPT_DIR}", file=sys.stderr)
            return 2
        print(f"scoring {len(paths)} epoch checkpoint(s) over {len(tiles)} modules, "
              f"through predict()")
        return _sweep_epochs(paths, tiles, a.out)

    model = (HotspotUNet.from_pretrained(str(a.checkpoint)) if a.checkpoint
             else HotspotUNet.from_pretrained())
    model.eval()

    m = _score(model, tiles)
    tp, fp, fn, tn = m["tp"], m["fp"], m["fn"], m["tn"]
    prec = m["module_precision"]; rec = m["module_recall"]; f1 = m["module_f1"]
    base = m["base_rate"]
    base_f1 = m["fire_on_everything_baseline"]["f1"]
    n_defective = m["n_defective"]; n_healthy = m["n_healthy"]

    rec_out = {
        "checkpoint": str(a.checkpoint) if a.checkpoint else "from_pretrained default",
        "corpus": f"irsad_v1/{a.split}",
        "unit": "module (one verdict per chip, via predict())",
        "measured_through": "HotspotUNet.predict — the production path, not a reimplementation",
        "n_modules": len(tiles),
        "n_defective": n_defective,
        "n_healthy": n_healthy,
        "base_rate": base,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "module_precision": prec,
        "module_recall": rec,
        "module_f1": f1,
        "fires_on_healthy_rate": m["fires_on_healthy_rate"],
        "fire_on_everything_baseline": m["fire_on_everything_baseline"],
        "beats_baseline_f1": bool(f1 > base_f1),
        "honest_scope": (
            "IRSAD is a single corpus from a single team (Raptor Maps). This is "
            "cross-sample within-corpus, NOT held-out-site. It says nothing about "
            "Permian, which is out-of-distribution and unlabelled — that needs the "
            "gold set."
        ),
    }

    print(f"\n{'='*66}")
    print(f"MODULE-LEVEL evaluation, measured THROUGH predict()")
    print(f"  checkpoint: {rec_out['checkpoint']}")
    print(f"  corpus:     irsad_v1/{a.split}  |  {len(tiles)} modules  "
          f"({n_defective} defective, {n_healthy} healthy, base rate {100*base:.1f}%)")
    print(f"{'='*66}")
    print(f"  precision        {100*prec:6.1f}%")
    print(f"  recall           {100*rec:6.1f}%")
    print(f"  F1               {100*f1:6.1f}%")
    print(f"  fires on healthy {100*m['fires_on_healthy_rate']:6.1f}%")
    print(f"\n  fire-on-everything baseline: precision {100*base:.1f}%  recall 100.0%  "
          f"F1 {100*base_f1:.1f}%")
    print(f"  -> beats the no-information baseline: "
          f"{'YES' if f1 > base_f1 else 'NO'} ({100*f1:.1f}% vs {100*base_f1:.1f}%)")

    if a.out:
        a.out.write_text(json.dumps(rec_out, indent=2), encoding="utf-8")
        print(f"\n  wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
