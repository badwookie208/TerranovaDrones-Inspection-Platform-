"""
Drive a short training run of ``CropStressSegmenter`` against the
synthetic agriculture crop-stress dataset. Mirrors the other three
domains' synthetic training drivers.

Produces:

  - ``ml/training/agriculture/checkpoints/epoch_<NNNN>.pt`` per epoch
  - ``ml/training/agriculture/checkpoints/crop_stress_segmenter-0.1.0-candidate.pt``
    (best val_loss epoch copied to this name)
  - ``ml/training/agriculture/checkpoints/training_run.json``

Multi-class 4-way segmentation, CPU, ~10 epochs, batch 4. Synthetic data
only — see the model card for the production-training path
(Agriculture-Vision license review + ADR, or customer field captures
gated by farmer-data privacy agreements).

Run::

    python scripts/train_agriculture_crop_stress_synthetic.py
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

from ml.inference.agriculture.models.crop_stress_segmenter import (  # noqa: E402
    CropStressSegmenter,
)
from ml.training.agriculture.crop_stress_train import (  # noqa: E402
    CropStressDataset,
    FocalTverskyLoss,
)

DATA_ROOT = REPO_ROOT / "ml" / "training" / "agriculture" / "data" / "synthetic_v1"
CKPT_DIR = REPO_ROOT / "ml" / "training" / "agriculture" / "checkpoints"
CANDIDATE_NAME = "crop_stress_segmenter-0.1.0-candidate.pt"
N_CLASSES = 4
CLASS_NAMES = ("high", "medium", "low", "none")


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _evaluate(
    model: CropStressSegmenter,
    loader: DataLoader,
    device: torch.device,
    loss_fn: FocalTverskyLoss,
) -> dict:
    """Compute val loss + per-class precision/recall/F1/IoU + pixel accuracy
    + confusion matrix on the whole val split."""
    model.eval()
    total_loss = 0.0
    n_batches = 0
    confusion = np.zeros((N_CLASSES, N_CLASSES), dtype=np.int64)
    with torch.no_grad():
        for batch in loader:
            inputs = batch["input"].to(device)
            targets = batch["target"].to(device)
            out = model(inputs)
            loss = loss_fn(out["vigor_logits"], targets)
            total_loss += float(loss.detach().cpu())
            n_batches += 1
            preds = torch.argmax(out["vigor_logits"], dim=1)        # (B, H, W)
            for c_gt in range(N_CLASSES):
                gt_mask = (targets == c_gt)
                if not gt_mask.any():
                    continue
                pred_in_gt = preds[gt_mask]
                for c_pred in range(N_CLASSES):
                    confusion[c_gt, c_pred] += int((pred_in_gt == c_pred).sum().item())

    val_loss = total_loss / max(n_batches, 1)
    total_px = int(confusion.sum())
    correct_px = int(np.trace(confusion))
    pixel_accuracy = correct_px / max(total_px, 1)

    per_class: dict[int, dict[str, float]] = {}
    for c in range(N_CLASSES):
        tp = int(confusion[c, c])
        fp = int(confusion[:, c].sum() - tp)
        fn = int(confusion[c, :].sum() - tp)
        prec = tp / max(tp + fp, 1)
        rec = tp / max(tp + fn, 1)
        f1 = (2 * prec * rec / max(prec + rec, 1e-9))
        iou = tp / max(tp + fp + fn, 1)
        per_class[c] = {
            "precision": prec, "recall": rec, "f1": f1, "iou": iou,
            "support_px": int(confusion[c, :].sum()),
        }

    macro_f1 = float(np.mean([per_class[c]["f1"] for c in range(N_CLASSES)]))
    macro_iou = float(np.mean([per_class[c]["iou"] for c in range(N_CLASSES)]))

    return {
        "val_loss": val_loss,
        "pixel_accuracy": pixel_accuracy,
        "macro_f1": macro_f1,
        "macro_iou": macro_iou,
        "per_class": per_class,
        "confusion_matrix": confusion.tolist(),
        "total_px": total_px,
        "correct_px": correct_px,
    }


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("train_agriculture_crop_stress_synthetic")

    if not DATA_ROOT.is_dir():
        logger.error(
            "Dataset not found at %s. Run scripts/generate_agriculture_crop_stress_synthetic_dataset.py first.",
            DATA_ROOT,
        )
        return 2

    torch.manual_seed(42)
    np.random.seed(42)

    device = torch.device("cpu")
    epochs = 10
    batch_size = 4
    lr = 1e-3

    train_ds = CropStressDataset(DATA_ROOT, split="train")
    val_ds = CropStressDataset(DATA_ROOT, split="val")
    logger.info(
        "datasets ready: train=%d tiles, val=%d tiles",
        len(train_ds), len(val_ds),
    )

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=0)

    model = CropStressSegmenter(in_channels=5).to(device)
    optimiser = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimiser, T_max=epochs)
    loss_fn = FocalTverskyLoss(alpha=0.7, beta=0.3, gamma=0.75)

    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    epoch_records: list[dict] = []
    best_val_loss = float("inf")
    best_ckpt_path: Path | None = None

    for epoch in range(epochs):
        model.train()
        running_loss = 0.0
        n_batches = 0
        for batch in train_loader:
            inputs = batch["input"].to(device)
            targets = batch["target"].to(device)
            optimiser.zero_grad(set_to_none=True)
            out = model(inputs)
            loss = loss_fn(out["vigor_logits"], targets)
            loss.backward()
            optimiser.step()
            running_loss += float(loss.detach().cpu())
            n_batches += 1

        scheduler.step()
        train_loss = running_loss / max(n_batches, 1)
        val_metrics = _evaluate(model, val_loader, device, loss_fn)
        lr_now = optimiser.param_groups[0]["lr"]

        logger.info(
            "epoch=%d train_loss=%.4f val_loss=%.4f pix_acc=%.3f macro_f1=%.3f macro_iou=%.3f lr=%.2e",
            epoch, train_loss, val_metrics["val_loss"],
            val_metrics["pixel_accuracy"], val_metrics["macro_f1"],
            val_metrics["macro_iou"], lr_now,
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
        "class_names": list(CLASS_NAMES),
        "device": "cpu",
        "batch_size": batch_size,
        "lr": lr,
        "model": "CropStressSegmenter(in_channels=5, base_channels=32)",
        "loss": "FocalTverskyLoss(alpha=0.7, beta=0.3, gamma=0.75)",
        "training_data_kind": "synthetic_v1 (procedurally-generated 5-channel VI tiles)",
        "production_ready": False,
        "production_note": (
            "Synthetic-data training for pipeline validation only. Production "
            "deployment requires retraining on a real labelled corpus "
            "(Agriculture-Vision under documented license, customer flight "
            "captures with farmer-data-privacy agreement, or USDA NASS-style "
            "shared dataset)."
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
