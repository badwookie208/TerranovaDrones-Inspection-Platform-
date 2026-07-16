"""Train ModuleSegmenter on the Permian panel-row corpus (crop-to-module Phase 2).

Driver script — owns ``main()``; the reusable trainer lives in
``ml/training/solar/thermal/module_seg_train.py`` (house convention).

Corpus: ``ml/training/solar/thermal/data/permian_modules_v1`` (ADR-0032).
Build it first with ``scripts/adapt_permian_modules_to_npz.py`` — the tiles are
derived from confidential customer imagery and are never committed.

Writes ``ml/training/solar/thermal/checkpoints/module_segmenter-0.1.0-candidate.pt``
plus a ``training_run_*.json`` beside it, per the house checkpoint convention.

Stage is ``-candidate``, and that is not a formality: the model card's ``-shadow``
criteria require held-out-SITE evaluation, and this corpus is **one site, two
flights, one aircraft, one operator, one labeller**. A good number here licenses
"works on 2W Permian across two seasons" — not "works on solar farms".

Usage
-----
    python scripts/train_module_segmenter_permian.py --epochs 60
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import torch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.training.solar.thermal.module_seg_train import (  # noqa: E402
    PermianModuleDataset,
    evaluate,
    train,
)

DATA_ROOT = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "data" / "permian_modules_v1"
CKPT_DIR = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"
CANDIDATE_NAME = "module_segmenter-0.1.0-candidate.pt"


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--batch-size", type=int, default=2)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--base-channels", type=int, default=16)
    ap.add_argument("--data-root", type=Path, default=DATA_ROOT)
    ap.add_argument("--device", default=None)
    a = ap.parse_args()
    _setup_logging()
    log = logging.getLogger("train_module_segmenter")

    if not (a.data_root / "train").is_dir():
        raise SystemExit(
            f"corpus not found at {a.data_root}. Build it first:\n"
            "  python scripts/adapt_permian_modules_to_npz.py --export-dir "
            '"<Desktop>/permian data/module-seg-labelling"\n'
            "(needs the SD card; tiles are never committed — ADR-0032)"
        )

    cfg = {
        "data_root": str(a.data_root),
        "epochs": a.epochs,
        "batch_size": a.batch_size,
        "lr": a.lr,
        "base_channels": a.base_channels,
    }
    if a.device:
        cfg["device"] = a.device

    model = train(cfg)

    device = torch.device(cfg.get("device", "cuda" if torch.cuda.is_available() else "cpu"))
    from torch.utils.data import DataLoader

    val_dl = DataLoader(PermianModuleDataset(a.data_root, "val"), batch_size=a.batch_size)
    train_dl = DataLoader(PermianModuleDataset(a.data_root, "train"), batch_size=a.batch_size)
    val_m = evaluate(model, val_dl, device)
    train_m = evaluate(model, train_dl, device)

    log.info("FINAL val  : %s", val_m)
    log.info("FINAL train: %s", train_m)
    # A large train-vs-val IoU gap on 49 tiles means memorisation, not learning.
    if train_m["iou"] and val_m["iou"]:
        log.info("train-val IoU gap: %.4f (large gap => overfitting 49 tiles)",
                 train_m["iou"] - val_m["iou"])

    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    out = CKPT_DIR / CANDIDATE_NAME
    torch.save({"model_state_dict": model.state_dict()}, out)
    log.info("wrote %s", out)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (CKPT_DIR / f"training_run_module_segmenter_{stamp}.json").write_text(
        json.dumps({
            "model": "module_segmenter",
            "semver": "0.1.0",
            "stage": "candidate",
            "cfg": cfg,
            "val": val_m,
            "train": train_m,
            "corpus": "permian_modules_v1",
            "corpus_manifest": str(a.data_root / "MANIFEST.json"),
            "honest_scope": (
                "One site (2W Permian), two flights (2026-07-14 summer noon / "
                "2026-01-20 winter afternoon), one aircraft (M3T), one operator, "
                "one labeller (no inter-rater agreement). Two seasons and two "
                "tracker tilts, which is the failure mode most likely to bite "
                "first -- but NOT site-general. Stage stays -candidate: the model "
                "card's -shadow criteria require held-out-SITE evaluation."
            ),
            "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        }, indent=2),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
