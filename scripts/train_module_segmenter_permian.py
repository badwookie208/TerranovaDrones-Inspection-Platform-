"""Train ModuleSegmenter on the Permian panel-row corpora (crop-to-module Phase 2).

Driver script — owns ``main()``; the reusable trainer lives in
``ml/training/solar/thermal/module_seg_train.py`` (house convention).

Corpora (ADR-0032 — tiles are derived from confidential customer imagery and are
never committed; rebuild them with the adapters):

* ``permian_modules_v1`` (49/12) — ``scripts/adapt_permian_modules_to_npz.py``
* ``block072_rows_v1``   (24/9)  — ``scripts/adapt_block072_rows_to_npz.py``

Pass ``--data-root`` more than once to train on several at once. ``--val-root``
picks which corpus supplies the held-out split; it defaults to the FIRST
``--data-root``.

Writes ``<--out-name>`` into ``ml/training/solar/thermal/checkpoints/`` plus a
``training_run_*.json`` beside it, per the house checkpoint convention.

⚠️ **This driver does NOT overwrite the served checkpoint.** ``--out-name``
defaults to a ``.new`` sidecar, and promoting a retrain to
``module_segmenter-0.1.0-candidate.pt`` is a separate, deliberate copy — after
``scripts/eval_module_segmenter_vs_truth.py`` says it beats the pinned bar on
frames it never trained on. A trainer that writes straight over the weights the
pipeline loads can silently regress every downstream head.

Stage is ``-candidate``, and that is not a formality: the model card's ``-shadow``
criteria require held-out-SITE evaluation, and these corpora are **one site, three
flights, one aircraft, one operator, one labeller**. A good number here licenses
"works on 2W Permian across two seasons" — not "works on solar farms".

Usage
-----
    python scripts/train_module_segmenter_permian.py --epochs 60 \
        --data-root ml/training/solar/thermal/data/permian_modules_v1 \
        --data-root ml/training/solar/thermal/data/block072_rows_v1 \
        --val-root  ml/training/solar/thermal/data/block072_rows_v1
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

# The module docstring is this script's --help text and it contains non-cp1252
# characters, so on the Windows console `--help` dies inside argparse before printing
# anything. House pattern, same as tnv/detect.py::cli.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from ml.training.solar.thermal.module_seg_train import (  # noqa: E402
    PermianModuleDataset,
    build_train_dataset,
    evaluate,
    train,
)

DATA_DIR = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "data"
DATA_ROOT = DATA_DIR / "permian_modules_v1"
CKPT_DIR = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"
#: Imported, NOT duplicated. This constant exists so the driver can refuse to
#: overwrite the weights the pipeline actually loads — a copy of the literal would
#: keep guarding 0.1.0 after 0.2.0 was promoted, i.e. it would guard the wrong file
#: while still looking correct. Caught exactly that way during the 0.2.0 promotion.
from ml.inference.solar.thermal.models.module_segmenter import (  # noqa: E402
    _DEFAULT_CKPT as SERVED_NAME,
)
DEFAULT_OUT_NAME = "module_segmenter-retrain.new.pt"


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
    ap.add_argument("--data-root", type=Path, action="append", default=None,
                    help="corpus root; repeat to train on several. "
                         f"Default: {DATA_ROOT.name}")
    ap.add_argument("--val-root", type=Path, default=None,
                    help="corpus supplying the held-out val split "
                         "(default: the first --data-root)")
    ap.add_argument("--select", choices=("last", "best_val"), default="last",
                    help="which epoch's weights to keep. 'last' (default) is the "
                         "honest one — 'best_val' picks the epoch that scores best "
                         "on the very split used to report the result.")
    ap.add_argument("--out-name", default=DEFAULT_OUT_NAME,
                    help="checkpoint filename under checkpoints/. Deliberately NOT "
                         f"{SERVED_NAME} — promote by hand once it beats the bar.")
    ap.add_argument("--semver", default=None,
                    help="record a semver in the training-run JSON. Default None: a "
                         "training run has no version until it is promoted.")
    ap.add_argument("--stage", default=None,
                    help="record a stage (candidate/shadow/prod) in the training-run "
                         "JSON. Default None, for the same reason as --semver.")
    ap.add_argument("--device", default=None)
    a = ap.parse_args()
    _setup_logging()
    log = logging.getLogger("train_module_segmenter")

    roots = [Path(r) for r in (a.data_root or [DATA_ROOT])]
    for r in roots:
        if not (r / "train").is_dir():
            raise SystemExit(
                f"corpus not found at {r}. Build it first with the matching "
                "adapter in scripts/ (needs the SD card; tiles are never "
                "committed — ADR-0032)"
            )
    val_root = a.val_root or roots[0]
    if not (val_root / "val").is_dir():
        raise SystemExit(f"val split not found at {val_root / 'val'}")

    if a.out_name == SERVED_NAME:
        log.warning("--out-name is the SERVED checkpoint: this run will replace the "
                    "weights the pipeline loads, before anything has scored them")

    cfg = {
        "data_root": [str(r) for r in roots],
        "val_root": str(val_root),
        "epochs": a.epochs,
        "batch_size": a.batch_size,
        "lr": a.lr,
        "base_channels": a.base_channels,
        "select": a.select,
    }
    if a.device:
        cfg["device"] = a.device

    model = train(cfg)

    device = torch.device(cfg.get("device", "cuda" if torch.cuda.is_available() else "cpu"))
    from torch.utils.data import DataLoader

    val_dl = DataLoader(PermianModuleDataset(val_root, "val"), batch_size=a.batch_size)
    train_dl = DataLoader(build_train_dataset(roots), batch_size=a.batch_size)
    val_m = evaluate(model, val_dl, device)
    train_m = evaluate(model, train_dl, device)

    log.info("FINAL val  (%s): %s", val_root.name, val_m)
    log.info("FINAL train (%d corpora): %s", len(roots), train_m)
    # A large train-vs-val IoU gap on a corpus this small means memorisation.
    if train_m["iou"] and val_m["iou"]:
        log.info("train-val IoU gap: %.4f (large gap => memorising, not learning)",
                 train_m["iou"] - val_m["iou"])
    # ASCII only: the Windows console is cp1252 and a stray em-dash crashes the
    # logging handler mid-run, after the training is already spent.
    log.info("NOTE: these are TILE metrics at threshold 0.5. The bar is measured "
             "through segment() at 0.6 - run scripts/eval_module_segmenter_vs_truth.py")

    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    out = CKPT_DIR / a.out_name
    torch.save({"model_state_dict": model.state_dict()}, out)
    log.info("wrote %s", out)

    # The other epoch's weights, saved beside it and labelled for what they are.
    best_state = cfg.pop("_best_val_state", None)
    if best_state is not None and a.select != "best_val":
        alt = CKPT_DIR / a.out_name.replace(".pt", ".bestval.pt")
        torch.save({"model_state_dict": best_state}, alt)
        log.info("wrote %s (epoch %s, chosen BY the val split - optimistic)",
                 alt, cfg.get("_best_val_epoch"))

    history = cfg.pop("_history", [])
    cfg.pop("_last_epoch_state", None)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (CKPT_DIR / f"training_run_module_segmenter_{stamp}.json").write_text(
        json.dumps({
            "model": "module_segmenter",
            # A training run has NO version. The version is assigned at PROMOTION,
            # when a checkpoint is copied to a semver filename and `_version.py` is
            # moved to match. This field was hardcoded "0.1.0" until 2026-08-02, so
            # every record the driver ever wrote — including the run that produced
            # 0.2.0 — claimed to be 0.1.0. Pass --semver/--stage at promotion time
            # if you want them recorded; otherwise they stay null, which is true.
            "semver": a.semver,
            "stage": a.stage,
            "checkpoint": str(out),
            "cfg": cfg,
            "val": val_m,
            "train": train_m,
            "history": history,
            "corpora": [r.name for r in roots],
            "val_corpus": val_root.name,
            "corpus_manifests": [str(r / "MANIFEST.json") for r in roots],
            "metric_caveat": (
                "val/train here are TILE-level pixel metrics at threshold 0.5. "
                "The arc's bar is measured through ModuleSegmenter.segment() at "
                "threshold 0.6 against the operator's row outlines "
                "(scripts/eval_module_segmenter_vs_truth.py). The two are not "
                "interchangeable."
            ),
            "honest_scope": (
                "One site (2W Permian), three flights (2026-07-14 summer noon / "
                "2026-01-20 winter afternoon / 2026-07-31 block 072), one aircraft "
                "(M3T), one operator, one labeller (no inter-rater agreement). Two "
                "seasons and two tracker tilts, which is the failure mode most "
                "likely to bite first -- but NOT site-general. Stage stays "
                "-candidate: the model card's -shadow criteria require "
                "held-out-SITE evaluation."
            ),
            "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        }, indent=2),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
