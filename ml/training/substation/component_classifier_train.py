from __future__ import annotations

"""
Training scaffold for the substation ``ComponentClassifier`` head.

What IS implemented:
  - Cross-entropy loss for the 10-way multiclass component head.
  - Training-loop skeleton (AdamW + cosine LR + AMP + checkpoint dir).
  - Optional MLflow / W&B hooks gated behind cfg flags.

What is NOT yet implemented:
  - The dataset class body — pending dataset-format decision. Current
    candidates:
      * **EPRI Substation Component Imagery (ESCI-like)** — utility-shared
        labelled crops covering the IEC 62271 / NETA component taxonomy.
        License + provenance pending utility-by-utility data-sharing
        agreement (compliance agent owns the legal review).
      * **Synthetic substation imagery** with component-class injection —
        large but distribution-shift risk vs field captures.
      * **Field captures with operator-drawn polygons** — large, noisy
        labels; would require label-noise-aware training and a careful
        BCSI/CEII scrub before any data leaves the utility's perimeter.

  License + provenance must be confirmed for every source before any
  training run is committed (cv-ml hard rule; reinforced by the NERC CIP
  overlay).

No ``if __name__ == "__main__"`` block — training is driven via a config
dict passed in from the orchestration layer; bare-script execution would
bypass our experiment-tracking conventions and (more importantly) the
data-classification preflight check that compliance requires for any
substation training run.
"""

import logging
import os
from pathlib import Path
from typing import Any, Optional

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset

from ml.inference.substation.models.component_classifier import (
    ComponentClassifier,
)


logger = logging.getLogger(__name__)

CHECKPOINT_DIR = Path(__file__).resolve().parent / "checkpoints" / "component"


# --------------------------------------------------------------------------- #
# Dataset                                                                      #
# --------------------------------------------------------------------------- #


class SubstationComponentDataset(Dataset):
    """
    Substation component-classification training dataset (npz-per-crop format).

    Each split directory under ``root`` contains ``tile_*.npz`` archives with
    an ``image`` (float32 HxW thermal crop) and ``class_id`` (int8 scalar)
    array. Matches the synthetic v1 generator at
    ``scripts/generate_substation_component_synthetic_dataset.py``; a real-data
    dataset (EPRI ESCI-like or utility-shared crops) is expected to be baked
    into the same shape so this loader stays unchanged.

    Returns ``(image_tensor[1, H, W], class_id_long)`` — image float32 with
    mean subtracted (per-crop), label is a 0-D ``torch.long`` keyed off
    ``ComponentClassifier.CLASS_NAMES``.
    """

    def __init__(self, root: str | os.PathLike, split: str = "train") -> None:
        self.root = Path(root)
        self.split = split
        split_dir = self.root / split
        if not split_dir.is_dir():
            raise FileNotFoundError(
                f"SubstationComponentDataset: split directory not found: {split_dir}. "
                "Run scripts/generate_substation_component_synthetic_dataset.py first, "
                "or point root at a real dataset that follows the npz-per-crop "
                "shape (see model card for the format spec)."
            )
        self._index: list[Path] = sorted(split_dir.glob("tile_*.npz"))
        if not self._index:
            raise FileNotFoundError(
                f"SubstationComponentDataset: no tile_*.npz files in {split_dir}"
            )

    def __len__(self) -> int:
        return len(self._index)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, torch.Tensor]:
        path = self._index[idx]
        with np.load(path) as bundle:
            image = bundle["image"].astype("float32")
            class_id = int(bundle["class_id"])
        # Mean-subtract per crop to centre the BatchNorm running stats around 0.
        image = image - float(image.mean())
        image_t = torch.from_numpy(image).unsqueeze(0)          # (1, H, W)
        label_t = torch.tensor(class_id, dtype=torch.long)      # 0-D long
        return image_t, label_t


# --------------------------------------------------------------------------- #
# Loss                                                                         #
# --------------------------------------------------------------------------- #


def component_cross_entropy(
    logits: torch.Tensor,
    targets: torch.Tensor,
    *,
    class_weights: Optional[torch.Tensor] = None,
) -> torch.Tensor:
    """Standard multiclass cross-entropy.

    Substation component classes are highly imbalanced in any field
    dataset (transformer tanks and porcelain bushings dominate; arrester
    and CT/PT housings are rare). The ``class_weights`` argument is the
    intended knob; computing inverse-frequency weights from the training
    set is the dataset-side responsibility once the format lands.
    """
    return nn.functional.cross_entropy(logits, targets, weight=class_weights)


# --------------------------------------------------------------------------- #
# Train loop                                                                   #
# --------------------------------------------------------------------------- #


def _maybe_init_wandb(cfg: dict) -> Any:
    # Boolean opt-in via cfg["use_wandb"]; optional string config via
    # cfg["wandb_project"] (falls back to a per-domain default project name).
    # Pattern unified across all six training scripts on 2026-05-23 — see
    # compliance/frameworks/cloud_service_governance.md §2.1.
    if not cfg.get("use_wandb"):
        return None
    import wandb  # type: ignore[import-untyped]

    wandb_project = cfg.get("wandb_project") or "tnv-substation-default"
    return wandb.init(
        project=wandb_project,
        config=cfg,
    )


def _maybe_start_mlflow(cfg: dict) -> Any:
    # Boolean opt-in via cfg["use_mlflow"]; optional string config via
    # cfg["mlflow_uri"] (when set, becomes the MLflow tracking URI).
    # Pattern unified across all six training scripts on 2026-05-23.
    if not cfg.get("use_mlflow"):
        return None
    import mlflow  # type: ignore[import-untyped]

    mlflow_uri = cfg.get("mlflow_uri")
    if mlflow_uri:
        mlflow.set_tracking_uri(mlflow_uri)
    mlflow.set_experiment(cfg.get("mlflow_experiment", "tnv-substation-component"))
    return mlflow.start_run()


def train(cfg: dict) -> None:
    """Run a training loop for ``ComponentClassifier``.

    ``cfg`` is a plain dict so this scaffold has no Hydra/OmegaConf
    dependency. Required keys (fail loudly if missing):

      - ``data_root``     : path to dataset root
      - ``epochs``        : int
      - ``batch_size``    : int
      - ``lr``            : float
      - ``device``        : "cuda" | "cpu"
      - ``in_channels``   : 1 (thermal) | 3 (rgb)

    Optional keys:

      - ``use_wandb``         (bool; gates W&B opt-in)
      - ``wandb_project``     (str; optional W&B project name; default
                               ``"tnv-substation-default"`` under the gate)
      - ``use_mlflow``        (bool; gates MLflow opt-in)
      - ``mlflow_uri``        (str; optional MLflow tracking URI under the gate)
      - ``checkpoint_every``  (int, epochs)
      - ``mixed_precision``   (bool; defaults True on cuda)
      - ``num_workers``       (int; defaults 4)
      - ``weight_decay``      (float; defaults 1e-4)
      - ``class_weights``     (list[float], len 10; defaults None)
    """
    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    device = torch.device(cfg["device"])
    epochs = int(cfg["epochs"])
    in_channels = int(cfg["in_channels"])

    train_ds = SubstationComponentDataset(cfg["data_root"], split="train")
    val_ds = SubstationComponentDataset(cfg["data_root"], split="val")
    train_loader = DataLoader(
        train_ds,
        batch_size=cfg["batch_size"],
        shuffle=True,
        num_workers=cfg.get("num_workers", 4),
        pin_memory=device.type == "cuda",
    )
    val_loader = DataLoader(
        val_ds,
        batch_size=cfg["batch_size"],
        shuffle=False,
        num_workers=cfg.get("num_workers", 4),
        pin_memory=device.type == "cuda",
    )

    model = ComponentClassifier(in_channels=in_channels).to(device)
    optimiser = torch.optim.AdamW(
        model.parameters(),
        lr=float(cfg["lr"]),
        weight_decay=float(cfg.get("weight_decay", 1e-4)),
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimiser, T_max=epochs
    )
    use_amp = bool(cfg.get("mixed_precision", device.type == "cuda"))
    scaler = torch.amp.GradScaler(enabled=use_amp)

    class_weights_cfg = cfg.get("class_weights")
    class_weights: Optional[torch.Tensor]
    if class_weights_cfg is not None:
        class_weights = torch.tensor(
            list(class_weights_cfg), dtype=torch.float32, device=device
        )
    else:
        class_weights = None

    wandb_run = _maybe_init_wandb(cfg)
    mlflow_run = _maybe_start_mlflow(cfg)

    try:
        for epoch in range(epochs):
            model.train()
            running_loss = 0.0
            n_batches = 0
            for batch in train_loader:
                inputs, targets = batch  # Dataset owns the shape.
                inputs = inputs.to(device, non_blocking=True)
                targets = targets.to(device, non_blocking=True)

                optimiser.zero_grad(set_to_none=True)
                with torch.amp.autocast(device_type=device.type, enabled=use_amp):
                    out = model(inputs)
                    loss = component_cross_entropy(
                        out["class_logits"],
                        targets,
                        class_weights=class_weights,
                    )
                scaler.scale(loss).backward()
                scaler.step(optimiser)
                scaler.update()

                running_loss += float(loss.detach().cpu())
                n_batches += 1

            scheduler.step()
            avg_train_loss = running_loss / max(n_batches, 1)

            # Validation.
            model.eval()
            val_loss = 0.0
            n_val = 0
            with torch.no_grad():
                for batch in val_loader:
                    inputs, targets = batch
                    inputs = inputs.to(device, non_blocking=True)
                    targets = targets.to(device, non_blocking=True)
                    out = model(inputs)
                    val_loss += float(
                        component_cross_entropy(
                            out["class_logits"],
                            targets,
                            class_weights=class_weights,
                        )
                        .detach()
                        .cpu()
                    )
                    n_val += 1
            avg_val_loss = val_loss / max(n_val, 1)

            logger.info(
                "epoch=%d train_loss=%.4f val_loss=%.4f lr=%.2e",
                epoch,
                avg_train_loss,
                avg_val_loss,
                optimiser.param_groups[0]["lr"],
            )

            if wandb_run is not None:
                wandb_run.log(
                    {
                        "epoch": epoch,
                        "train_loss": avg_train_loss,
                        "val_loss": avg_val_loss,
                    }
                )
            if mlflow_run is not None:
                import mlflow  # type: ignore[import-untyped]

                mlflow.log_metric("train_loss", avg_train_loss, step=epoch)
                mlflow.log_metric("val_loss", avg_val_loss, step=epoch)

            if (epoch + 1) % int(cfg.get("checkpoint_every", 1)) == 0:
                ckpt_path = CHECKPOINT_DIR / f"epoch_{epoch:04d}.pt"
                torch.save(
                    {
                        "epoch": epoch,
                        "model_state_dict": model.state_dict(),
                        "optimiser_state_dict": optimiser.state_dict(),
                        "scheduler_state_dict": scheduler.state_dict(),
                        "config": cfg,
                    },
                    ckpt_path,
                )
                logger.info("wrote checkpoint %s", ckpt_path)
    finally:
        if wandb_run is not None:
            wandb_run.finish()
        if mlflow_run is not None:
            import mlflow  # type: ignore[import-untyped]

            mlflow.end_run()


__all__ = [
    "SubstationComponentDataset",
    "component_cross_entropy",
    "train",
]
