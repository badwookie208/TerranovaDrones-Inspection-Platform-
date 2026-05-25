"""
Drive a short training run of ``OgiPlumeUNet`` against the synthetic
methane OGI dataset. Mirrors ``scripts/train_solar_hotspot_synthetic.py``.

Produces:

  - ``ml/training/oil_gas/methane/checkpoints/epoch_<NNNN>.pt`` per epoch
  - ``ml/training/oil_gas/methane/checkpoints/ogi_plume_unet-0.1.0-candidate.pt``
    (best val_loss epoch copied to this name)
  - ``ml/training/oil_gas/methane/checkpoints/training_run.json``
    (per-epoch loss + pixel metrics)

CPU, ~10 epochs, batch 4. Synthetic data only — see the model card for
the production-training path (real Stanford METEC-grade controlled-release
data is the next ADR).

Run::

    python scripts/train_methane_ogi_synthetic.py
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

from ml.inference.oil_gas.methane.models.ogi_plume_unet import OgiPlumeUNet  # noqa: E402
from ml.training.oil_gas.methane.ogi_train import (  # noqa: E402
    OgiPlumeDataset,
    focal_tversky_loss,
)

DATA_ROOT = REPO_ROOT / "ml" / "training" / "oil_gas" / "methane" / "data" / "synthetic_v1"
CKPT_DIR = REPO_ROOT / "ml" / "training" / "oil_gas" / "methane" / "checkpoints"
CANDIDATE_NAME = "ogi_plume_unet-0.1.0-candidate.pt"


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _evaluate(model: OgiPlumeUNet, loader: DataLoader, device: torch.device) -> dict:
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
    logger = logging.getLogger("train_methane_ogi_synthetic")

    if not DATA_ROOT.is_dir():
        logger.error(
            "Dataset not found at %s. Run scripts/generate_methane_ogi_synthetic_dataset.py first.",
            DATA_ROOT,
        )
        return 2

    torch.manual_seed(42)
    np.random.seed(42)

    device = torch.device("cpu")
    epochs = 10
    batch_size = 4
    lr = 1e-3

    train_ds = OgiPlumeDataset(DATA_ROOT, split="train")
    val_ds = OgiPlumeDataset(DATA_ROOT, split="val")
    logger.info(
        "datasets ready: train=%d tiles, val=%d tiles",
        len(train_ds), len(val_ds),
    )

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=0)

    model = OgiPlumeUNet().to(device)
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

        ckpt_path = CKPT_DIR / f"epoch_{epoch:04d}.pt"
        torch.save({"epoch": epoch, "model_state_dict": model.state_dict()}, ckpt_path)
        if val_metrics["val_loss"] < best_val_loss:
            best_val_loss = val_metrics["val_loss"]
            best_ckpt_path = ckpt_path

    if best_ckpt_path is None:
        logger.error("no checkpoint produced")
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
        "model": "OgiPlumeUNet(in_channels=1, base_channels=32, temporal_frames=8) — trained via T=1 temporal-MIP shortcut",
        "loss": "focal_tversky(alpha=0.7, beta=0.3, gamma=0.75)",
        "training_data_kind": "synthetic_v1 (procedurally-generated OGI plume tiles)",
        "production_ready": False,
        "production_note": (
            "Synthetic-data training for pipeline validation only. Production "
            "deployment requires retraining on real controlled-release data "
            "(Stanford METEC-grade or equivalent), and the temporal-attention "
            "block has only been exercised at T=1; full temporal training "
            "requires multi-frame inputs the synthetic v1 generator does not "
            "produce."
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
