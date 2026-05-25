from __future__ import annotations

"""
Training scaffold for the OGI plume U-Net.

The body of this file is deliberately incomplete — the dataset format is the
gating question (held-out controlled-release video vs synthetic CFD plumes vs
field captures with weak labels) and is owned by `cv-ml` + `compliance`
jointly. Once that is locked the dataset class below moves from `raise
NotImplementedError` to a real implementation.

What IS implemented:
  - The focal Tversky loss (Abraham & Khan 2018) — pure-math, exact formula.
  - The training-loop skeleton (AdamW + cosine LR + AMP + checkpoint dir).
  - Optional MLflow / W&B hooks gated behind cfg flags.

No `if __name__ == "__main__"` block — training is driven via a config dict
passed in from the orchestration layer; we do not want bare-script execution
that bypasses our experiment-tracking conventions.
"""

import logging
import os
from pathlib import Path
from typing import Any, Optional

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset

from ml.inference.oil_gas.methane.models.ogi_plume_unet import OgiPlumeUNet


logger = logging.getLogger(__name__)

CHECKPOINT_DIR = Path(__file__).resolve().parent / "checkpoints"


# ---------------------------------------------------------------------------- #
# Dataset                                                                       #
# ---------------------------------------------------------------------------- #


class OgiPlumeDataset(Dataset):
    """
    OGI plume training dataset (npz-per-tile format).

    Each split directory under ``root`` contains ``tile_*.npz`` archives with
    an ``image`` (float32 HxW absorption-contrast field) and ``mask`` (uint8
    HxW, 0 or 1) array. Matches the synthetic v1 generator at
    ``scripts/generate_methane_ogi_synthetic_dataset.py`` and is the same
    shape a future real-data dataset (METEC-derived, customer captures, etc.)
    is expected to be baked into so this loader stays unchanged.

    Returns ``(image_tensor[1, H, W], mask_tensor[1, H, W])`` — both float32,
    mask in {0.0, 1.0}. ``OgiPlumeUNet.forward`` accepts the resulting
    ``(B, 1, H, W)`` via its temporal-MIP shortcut (T implicit = 1); the
    temporal-attention block is exercised but with a single frame.
    """

    def __init__(self, root: str | os.PathLike, split: str = "train") -> None:
        self.root = Path(root)
        self.split = split
        split_dir = self.root / split
        if not split_dir.is_dir():
            raise FileNotFoundError(
                f"OgiPlumeDataset: split directory not found: {split_dir}. "
                "Run scripts/generate_methane_ogi_synthetic_dataset.py first, "
                "or point root at a real dataset that follows the npz-per-tile "
                "shape (see model card for the format spec)."
            )
        self._index: list[Path] = sorted(split_dir.glob("tile_*.npz"))
        if not self._index:
            raise FileNotFoundError(
                f"OgiPlumeDataset: no tile_*.npz files in {split_dir}"
            )

    def __len__(self) -> int:
        return len(self._index)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, torch.Tensor]:
        path = self._index[idx]
        with np.load(path) as bundle:
            image = bundle["image"].astype("float32")
            mask = bundle["mask"].astype("float32")
        # OGI background subtraction has already been applied upstream; do
        # NOT mean-subtract again. The values are mean-zero contrast residuals.
        image_t = torch.from_numpy(image).unsqueeze(0)   # (1, H, W)
        mask_t = torch.from_numpy(mask).unsqueeze(0)     # (1, H, W)
        return image_t, mask_t


# ---------------------------------------------------------------------------- #
# Loss                                                                          #
# ---------------------------------------------------------------------------- #


def focal_tversky_loss(
    pred: torch.Tensor,
    target: torch.Tensor,
    alpha: float = 0.7,
    beta: float = 0.3,
    gamma: float = 0.75,
    eps: float = 1e-7,
) -> torch.Tensor:
    """
    Focal Tversky loss (Abraham & Khan 2018).

    The Tversky index generalises Dice with weighted FP / FN penalties:

        TI = TP / (TP + alpha * FN + beta * FP)

    The focal exponent ``gamma`` (< 1) focuses gradient on hard examples,
    which is a win on the methane plume problem because most pixels are easy
    background and the plume signature is sparse.

    Inputs:
      pred   : logits or sigmoid-activated probabilities, shape (B, 1, H, W)
      target : binary ground-truth mask, shape (B, 1, H, W)

    Returns a scalar loss tensor.
    """
    # If `pred` looks like logits (any value outside [0,1]) sigmoid first.
    if pred.min() < 0.0 or pred.max() > 1.0:
        pred = torch.sigmoid(pred)
    target = target.float()

    tp = (pred * target).sum(dim=(2, 3))
    fn = ((1.0 - pred) * target).sum(dim=(2, 3))
    fp = (pred * (1.0 - target)).sum(dim=(2, 3))

    ti = (tp + eps) / (tp + alpha * fn + beta * fp + eps)
    return ((1.0 - ti) ** gamma).mean()


# ---------------------------------------------------------------------------- #
# Train loop                                                                    #
# ---------------------------------------------------------------------------- #


def _maybe_init_wandb(cfg: dict) -> Any:
    # Boolean opt-in via cfg["use_wandb"]; optional string config via
    # cfg["wandb_project"] (falls back to a per-domain default project name).
    # Pattern unified across all six training scripts on 2026-05-23 — see
    # compliance/frameworks/cloud_service_governance.md §2.1.
    if not cfg.get("use_wandb"):
        return None
    import wandb  # type: ignore[import-untyped]

    wandb_project = cfg.get("wandb_project") or "tnv-methane-default"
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
    mlflow.set_experiment(cfg.get("mlflow_experiment", "tnv-methane-ogi"))
    return mlflow.start_run()


def train(cfg: dict) -> None:
    """Run a training loop.

    ``cfg`` is a plain dict so this scaffold has no Hydra/OmegaConf dependency
    pinned. Required keys (will fail loudly if missing):

      - ``data_root``     : path to the dataset root
      - ``epochs``        : int
      - ``batch_size``    : int
      - ``lr``            : float
      - ``device``        : "cuda" | "cpu"

    Optional keys:

      - ``use_wandb``         (bool; gates W&B opt-in)
      - ``wandb_project``     (str; optional W&B project name; default
                               ``"tnv-methane-default"`` under the gate)
      - ``use_mlflow``        (bool; gates MLflow opt-in)
      - ``mlflow_uri``        (str; optional MLflow tracking URI under the gate)
      - ``checkpoint_every``  (int, epochs)
      - ``mixed_precision``   (bool; defaults True on cuda)
    """
    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    device = torch.device(cfg["device"])
    epochs = int(cfg["epochs"])

    train_ds = OgiPlumeDataset(cfg["data_root"], split="train")
    val_ds = OgiPlumeDataset(cfg["data_root"], split="val")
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

    model = OgiPlumeUNet().to(device)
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

    wandb_run = _maybe_init_wandb(cfg)
    mlflow_run = _maybe_start_mlflow(cfg)

    try:
        for epoch in range(epochs):
            model.train()
            running_loss = 0.0
            n_batches = 0
            for batch in train_loader:
                inputs, targets = batch  # OgiPlumeDataset is responsible for shape.
                inputs = inputs.to(device, non_blocking=True)
                targets = targets.to(device, non_blocking=True)

                optimiser.zero_grad(set_to_none=True)
                with torch.amp.autocast(device_type=device.type, enabled=use_amp):
                    out = model(inputs)
                    loss = focal_tversky_loss(out["mask_logits"], targets)
                scaler.scale(loss).backward()
                scaler.step(optimiser)
                scaler.update()

                running_loss += float(loss.detach().cpu())
                n_batches += 1

            scheduler.step()
            avg_train_loss = running_loss / max(n_batches, 1)

            # Validation pass.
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
                        focal_tversky_loss(out["mask_logits"], targets)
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


__all__ = ["OgiPlumeDataset", "focal_tversky_loss", "train"]
