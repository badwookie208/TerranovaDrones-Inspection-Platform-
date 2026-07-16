"""
Train HotspotUNet on the IRSAD-adapted dataset.

Produces a candidate checkpoint at::

    ml/training/solar/thermal/checkpoints/hotspot_unet-0.4.0-candidate.pt

⚠️ **This script no longer reproduces 0.2.0, and 0.2.0 is not reproducible from
HEAD at all.** On 2026-07-16 the trainer's input transform was corrected: it had
applied ``image - image.mean()`` beneath a comment claiming that matched
``HotspotUNet.predict``'s pre-normalisation, while ``predict`` computed
``(x - median) / (1.4826 * MAD)``. Training now calls ``HotspotUNet.normalise``,
the same function ``predict`` calls, so the two cannot drift again. That is a
different input distribution, so this run produces a **different model** — it gets
a **new version** rather than silently overwriting the shipped 0.2.0 checkpoint
with something the name no longer describes.

0.4.0, not 0.3.0: that minor is taken by the in-progress class-aware workstream
(``train_solar_hotspot_irsad_class_aware.py``, ``hotspot_unet-0.3.0a-diagnostic.pt``).
Minor bump per ``_version.py``: same corpus, changed input pipeline.

The archived ``hotspot_unet-0.2.0-candidate.pt`` stays on disk as the lineage
record. To rebuild it you need the pre-2026-07-16 trainer.

The stage suffix is provisional ``-candidate`` at training time; promotion to
``-shadow`` is gated on the post-training eval metrics meeting the criteria in
``ml/cards/solar/thermal/hotspot_unet.md`` and on
``docs/templates/candidate-promotion-checklist.md``. **Evaluate through
``predict()`` and report a MODULE-level metric** — the pixel-level,
positive-chips-only numbers on 0.2.0's card were measured through the trainer's
transform and describe a pipeline production never ran.

This trains from RANDOM init (not from the synthetic checkpoint). The
clean lineage matters for the model card story — "trained on IRSAD" is
unambiguous; mixing in synthetic pretraining muddies the data provenance.
A two-stage synthetic-then-IRSAD pretrain is a reasonable follow-up but
is intentionally NOT what this run does.

Run::

    python scripts/train_solar_hotspot_irsad.py
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.solar.thermal.models.hotspot_unet import HotspotUNet  # noqa: E402
from ml.training.solar.thermal.hotspot_train import (  # noqa: E402
    SolarHotspotDataset,
    focal_tversky_loss,
)

DATA_ROOT = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "data" / "irsad_v1"
CKPT_DIR = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"
CANDIDATE_NAME = "hotspot_unet-0.4.0-candidate.pt"


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _evaluate(model: HotspotUNet, loader: DataLoader, device: torch.device) -> dict:
    """Compute val loss + pixel precision/recall/F1 + mean IoU on the loader."""
    model.eval()
    total_loss = 0.0
    n_batches = 0
    tp = fp = fn = tn = 0
    with torch.no_grad():
        for inputs, targets in loader:
            inputs = inputs.to(device)
            targets = targets.to(device)
            out = model(inputs)
            loss = focal_tversky_loss(out["mask_logits"], targets)
            total_loss += float(loss.detach().cpu())
            n_batches += 1

            preds = (torch.sigmoid(out["mask_logits"]) > 0.5).float()
            tp += int((preds * targets).sum().item())
            fp += int((preds * (1.0 - targets)).sum().item())
            fn += int(((1.0 - preds) * targets).sum().item())
            tn += int(((1.0 - preds) * (1.0 - targets)).sum().item())

    val_loss = total_loss / max(n_batches, 1)
    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = (2 * precision * recall / max(precision + recall, 1e-9))
    iou = tp / max(tp + fp + fn, 1)
    return {
        "val_loss": val_loss,
        "pixel_precision": precision,
        "pixel_recall": recall,
        "pixel_f1": f1,
        "pixel_iou": iou,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
    }


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("train_solar_hotspot_irsad")

    if not DATA_ROOT.is_dir():
        logger.error(
            "Dataset not found at %s. Run scripts/adapt_irsad_to_npz.py first.",
            DATA_ROOT,
        )
        return 2

    torch.manual_seed(42)
    np.random.seed(42)

    device = torch.device("cpu")
    epochs = 8         # shorter than synthetic's 10; IRSAD is harder & larger
    batch_size = 4
    lr = 1e-3

    train_ds = SolarHotspotDataset(DATA_ROOT, split="train")
    val_ds = SolarHotspotDataset(DATA_ROOT, split="val")
    logger.info(
        "datasets ready: train=%d tiles, val=%d tiles",
        len(train_ds), len(val_ds),
    )

    train_loader = DataLoader(
        train_ds, batch_size=batch_size, shuffle=True, num_workers=0,
    )
    val_loader = DataLoader(
        val_ds, batch_size=batch_size, shuffle=False, num_workers=0,
    )

    # Random init — clean lineage; no synthetic pretrain.
    model = HotspotUNet().to(device)
    optimiser = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimiser, T_max=epochs)

    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    epoch_records: list[dict] = []
    best_val_loss = float("inf")
    best_ckpt_path: Path | None = None

    for epoch in range(epochs):
        model.train()
        running_loss = 0.0
        n_batches = 0
        for inputs, targets in train_loader:
            inputs = inputs.to(device)
            targets = targets.to(device)
            optimiser.zero_grad(set_to_none=True)
            out = model(inputs)
            loss = focal_tversky_loss(out["mask_logits"], targets)
            loss.backward()
            optimiser.step()
            running_loss += float(loss.detach().cpu())
            n_batches += 1

        scheduler.step()
        train_loss = running_loss / max(n_batches, 1)
        val_metrics = _evaluate(model, val_loader, device)
        lr_now = optimiser.param_groups[0]["lr"]

        logger.info(
            "epoch=%d train_loss=%.4f val_loss=%.4f prec=%.3f rec=%.3f f1=%.3f iou=%.3f lr=%.2e",
            epoch, train_loss, val_metrics["val_loss"],
            val_metrics["pixel_precision"], val_metrics["pixel_recall"],
            val_metrics["pixel_f1"], val_metrics["pixel_iou"], lr_now,
        )

        record = {
            "epoch": epoch,
            "train_loss": train_loss,
            "lr": lr_now,
            **val_metrics,
        }
        epoch_records.append(record)

        ckpt_path = CKPT_DIR / f"irsad_epoch_{epoch:04d}.pt"
        torch.save({"epoch": epoch, "model_state_dict": model.state_dict()}, ckpt_path)
        if val_metrics["val_loss"] < best_val_loss:
            best_val_loss = val_metrics["val_loss"]
            best_ckpt_path = ckpt_path

    if best_ckpt_path is None:
        logger.error("no checkpoint produced")
        return 1

    # DO NOT select the candidate by val_loss. val_loss IS focal-Tversky
    # (alpha=0.7/beta=0.3), which prices a false negative ~2.3x a false
    # positive, so "lowest val_loss" is the most recall-biased (least precise)
    # epoch. Measured on the 0.4.0 run: val_loss picked epoch 6 (module-level
    # precision 50.5%) while epoch 0 scored 58.8% at the same F1. Selecting on a
    # proxy is only safe when the proxy tracks the thing you ship, and this one
    # is negatively correlated with the precision an O&M customer pays for.
    #
    # The candidate is chosen by MODULE-LEVEL metrics through predict() —
    # scripts/eval_solar_hotspot_module_level.py --epoch-glob 'irsad_epoch_*.pt'
    # — and set here explicitly. This is deliberately a MANUAL, RECORDED step,
    # not an automated argmax: on this corpus F1 is near-flat across epochs
    # (64.8-65.4%), so the choice is a precision/recall PREFERENCE, and burying
    # a preference in an argmax is how the val_loss bug happened in the first
    # place. See ml/cards/solar/thermal/hotspot_unet.md for the frontier table.
    SELECTED_EPOCH = 0   # 58.8% precision / 73.8% recall / F1 65.4% (module-level)
    selected_path = CKPT_DIR / f"irsad_epoch_{SELECTED_EPOCH:04d}.pt"
    logger.info(
        "candidate = epoch %d, chosen by module-level precision (NOT val_loss, "
        "which would pick epoch %d); see the model card frontier table",
        SELECTED_EPOCH, int(np.argmin([r["val_loss"] for r in epoch_records])),
    )
    candidate_path = CKPT_DIR / CANDIDATE_NAME
    candidate_path.write_bytes(selected_path.read_bytes())

    run_record = {
        "candidate_checkpoint": str(candidate_path),
        "selected_epoch": SELECTED_EPOCH,
        "selection_basis": (
            "module-level precision through predict(), NOT val_loss — see "
            "the model card frontier table and "
            "scripts/eval_solar_hotspot_module_level.py"
        ),
        "val_loss_would_have_picked_epoch": int(
            np.argmin([r["val_loss"] for r in epoch_records])
        ),
        "best_val_loss": best_val_loss,
        "epochs": epoch_records,
        "data_root": str(DATA_ROOT),
        "device": "cpu",
        "batch_size": batch_size,
        "lr": lr,
        "model": "HotspotUNet(base_channels=32, in_channels=1)",
        "loss": "focal_tversky(alpha=0.7, beta=0.3, gamma=0.75)",
        "training_data_kind": "irsad_v1 (IRSAD chips adapted via scripts/adapt_irsad_to_npz.py)",
        "production_ready": False,
        "production_note": (
            "Real-data training on a public benchmark. The chip-level "
            "labels were converted to per-pixel masks via a weak-label "
            "threshold heuristic (see MANIFEST.json in the data dir). "
            "Promotion to -shadow / -prod requires customer-site flight "
            "evaluation, not synthetic+benchmark alone."
        ),
    }
    (CKPT_DIR / "training_run_irsad_v040.json").write_text(
        json.dumps(run_record, indent=2), encoding="utf-8"
    )
    logger.info("candidate checkpoint: %s", candidate_path)
    logger.info("run summary: %s", CKPT_DIR / "training_run_irsad_v040.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
