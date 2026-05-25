"""
Drive a short training run of ``HotspotUNet`` against the synthetic v1
dataset. Produces a ``-candidate``-tagged checkpoint at::

    ml/training/solar/thermal/checkpoints/epoch_<NNNN>.pt

then renames the best (lowest val_loss) checkpoint to::

    ml/training/solar/thermal/checkpoints/hotspot_unet-0.1.0-candidate.pt

and writes a ``training_run.json`` next to it capturing the per-epoch
loss curve + final metrics. The model card should cite the json values
verbatim (no fabricated numbers).

The training is CPU-only, ~10 epochs, batch 4, ~5-10 minutes on a modern
laptop. Goal: demonstrate the training pipeline composes end-to-end and
produce a loadable checkpoint for ``HotspotUNet.from_pretrained``.

This is NOT a production training run. The synthetic data does not
represent field captures — see ``ml/cards/solar/thermal/hotspot_unet.md``
for the production training plan.

Run::

    python scripts/train_solar_hotspot_synthetic.py
"""
from __future__ import annotations

import io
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

DATA_ROOT = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "data" / "synthetic_v1"
CKPT_DIR = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"
CANDIDATE_NAME = "hotspot_unet-0.1.0-candidate.pt"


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
    logger = logging.getLogger("train_solar_hotspot_synthetic")

    if not DATA_ROOT.is_dir():
        logger.error(
            "Dataset not found at %s. Run scripts/generate_solar_hotspot_synthetic_dataset.py first.",
            DATA_ROOT,
        )
        return 2

    torch.manual_seed(42)
    np.random.seed(42)

    device = torch.device("cpu")
    epochs = 10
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
            "epoch=%d train_loss=%.4f val_loss=%.4f f1=%.3f iou=%.3f lr=%.2e",
            epoch, train_loss, val_metrics["val_loss"],
            val_metrics["pixel_f1"], val_metrics["pixel_iou"], lr_now,
        )

        record = {
            "epoch": epoch,
            "train_loss": train_loss,
            "lr": lr_now,
            **val_metrics,
        }
        epoch_records.append(record)

        # Per-epoch checkpoint
        ckpt_path = CKPT_DIR / f"epoch_{epoch:04d}.pt"
        torch.save({"epoch": epoch, "model_state_dict": model.state_dict()}, ckpt_path)
        if val_metrics["val_loss"] < best_val_loss:
            best_val_loss = val_metrics["val_loss"]
            best_ckpt_path = ckpt_path

    # Promote best to the candidate name + write run json
    if best_ckpt_path is None:
        logger.error("no checkpoint produced (loop did not iterate)")
        return 1
    candidate_path = CKPT_DIR / CANDIDATE_NAME
    candidate_path.write_bytes(best_ckpt_path.read_bytes())

    run_record = {
        "candidate_checkpoint": str(candidate_path),
        "best_epoch": int(np.argmin([r["val_loss"] for r in epoch_records])),
        "best_val_loss": best_val_loss,
        "epochs": epoch_records,
        "data_root": str(DATA_ROOT),
        "device": "cpu",
        "batch_size": batch_size,
        "lr": lr,
        "model": "HotspotUNet(base_channels=32, in_channels=1)",
        "loss": "focal_tversky(alpha=0.7, beta=0.3, gamma=0.75)",
        "training_data_kind": "synthetic_v1 (procedurally-generated tiles)",
        "production_ready": False,
        "production_note": (
            "Synthetic-data training for pipeline validation only. "
            "Production deployment requires retraining on a real labeled "
            "dataset (NREL InfraRed Solar Module Anomaly Dataset or equivalent)."
        ),
    }
    (CKPT_DIR / "training_run.json").write_text(
        json.dumps(run_record, indent=2), encoding="utf-8"
    )
    logger.info("candidate checkpoint: %s", candidate_path)
    logger.info("run summary: %s", CKPT_DIR / "training_run.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
