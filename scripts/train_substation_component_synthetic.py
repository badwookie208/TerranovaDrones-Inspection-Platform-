"""
Drive a short training run of ``ComponentClassifier`` against the
synthetic substation component crops. Mirrors the solar / methane
synthetic training drivers.

Produces:

  - ``ml/training/substation/checkpoints/component/epoch_<NNNN>.pt`` per epoch
  - ``ml/training/substation/checkpoints/component/component_classifier-0.1.0-candidate.pt``
    (best val_loss epoch copied to this name)
  - ``ml/training/substation/checkpoints/component/training_run.json``

Multiclass (10 classes), CPU, ~10 epochs, batch 16 (crops are 64x64 so we
fit more per batch than the 256x256 segmentation runs). Synthetic data
only — see the model card for the production-training path (real EPRI /
utility-shared component imagery, gated by data-sharing agreement +
NERC CIP scrub).

Run::

    python scripts/train_substation_component_synthetic.py
"""
from __future__ import annotations

import json
import logging
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.substation.models.component_classifier import (  # noqa: E402
    ComponentClassifier,
)
from ml.training.substation.component_classifier_train import (  # noqa: E402
    SubstationComponentDataset,
    component_cross_entropy,
)

DATA_ROOT = REPO_ROOT / "ml" / "training" / "substation" / "data" / "synthetic_v1"
CKPT_DIR = REPO_ROOT / "ml" / "training" / "substation" / "checkpoints" / "component"
CANDIDATE_NAME = "component_classifier-0.1.0-candidate.pt"


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _evaluate(
    model: ComponentClassifier,
    loader: DataLoader,
    device: torch.device,
    n_classes: int,
) -> dict:
    """Compute val loss + top-1 accuracy + per-class precision/recall/F1 +
    confusion matrix counts."""
    model.eval()
    total_loss = 0.0
    n_batches = 0
    # Confusion matrix: confusion[gt][pred] = count
    confusion = np.zeros((n_classes, n_classes), dtype=np.int64)
    with torch.no_grad():
        for inputs, targets in loader:
            inputs = inputs.to(device)
            targets = targets.to(device)
            out = model(inputs)
            loss = component_cross_entropy(out["class_logits"], targets)
            total_loss += float(loss.detach().cpu())
            n_batches += 1
            preds = torch.argmax(out["class_logits"], dim=1)
            for gt, pred in zip(targets.cpu().numpy(), preds.cpu().numpy()):
                confusion[int(gt), int(pred)] += 1

    val_loss = total_loss / max(n_batches, 1)
    total = int(confusion.sum())
    correct = int(np.trace(confusion))
    top1_acc = correct / max(total, 1)
    # Per-class precision / recall / F1
    per_class: dict[int, dict[str, float]] = {}
    for c in range(n_classes):
        tp = int(confusion[c, c])
        fp = int(confusion[:, c].sum() - tp)
        fn = int(confusion[c, :].sum() - tp)
        prec = tp / max(tp + fp, 1)
        rec = tp / max(tp + fn, 1)
        f1 = (2 * prec * rec / max(prec + rec, 1e-9))
        per_class[c] = {"precision": prec, "recall": rec, "f1": f1, "support": int(confusion[c, :].sum())}

    macro_f1 = float(np.mean([per_class[c]["f1"] for c in range(n_classes)]))
    return {
        "val_loss": val_loss,
        "top1_accuracy": top1_acc,
        "macro_f1": macro_f1,
        "per_class": per_class,
        "confusion_matrix": confusion.tolist(),
        "total": total,
        "correct": correct,
    }


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("train_substation_component_synthetic")

    if not DATA_ROOT.is_dir():
        logger.error(
            "Dataset not found at %s. Run scripts/generate_substation_component_synthetic_dataset.py first.",
            DATA_ROOT,
        )
        return 2

    torch.manual_seed(42)
    np.random.seed(42)

    device = torch.device("cpu")
    epochs = 10
    batch_size = 16
    lr = 1e-3

    train_ds = SubstationComponentDataset(DATA_ROOT, split="train")
    val_ds = SubstationComponentDataset(DATA_ROOT, split="val")
    logger.info(
        "datasets ready: train=%d crops, val=%d crops",
        len(train_ds), len(val_ds),
    )

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=0)

    model = ComponentClassifier(in_channels=1).to(device)
    n_classes = len(ComponentClassifier.CLASS_NAMES)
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
            loss = component_cross_entropy(out["class_logits"], targets)
            loss.backward()
            optimiser.step()
            running_loss += float(loss.detach().cpu())
            n_batches += 1

        scheduler.step()
        train_loss = running_loss / max(n_batches, 1)
        val_metrics = _evaluate(model, val_loader, device, n_classes)
        lr_now = optimiser.param_groups[0]["lr"]

        logger.info(
            "epoch=%d train_loss=%.4f val_loss=%.4f top1=%.3f macro_f1=%.3f lr=%.2e",
            epoch, train_loss, val_metrics["val_loss"],
            val_metrics["top1_accuracy"], val_metrics["macro_f1"], lr_now,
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
        "class_names": list(ComponentClassifier.CLASS_NAMES),
        "device": "cpu",
        "batch_size": batch_size,
        "lr": lr,
        "model": "ComponentClassifier(in_channels=1, base_channels=32, num_classes=10)",
        "loss": "cross_entropy",
        "training_data_kind": "synthetic_v1 (procedurally-generated component crops)",
        "production_ready": False,
        "production_note": (
            "Synthetic-data training for pipeline validation only. Production "
            "deployment requires a real labelled corpus (EPRI ESCI-like or "
            "utility-shared captures) with NERC CIP data-classification scrub "
            "and a documented data-sharing agreement."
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
