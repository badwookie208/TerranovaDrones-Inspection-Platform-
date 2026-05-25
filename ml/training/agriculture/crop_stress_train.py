from __future__ import annotations

"""
Training scaffold for the agriculture ``CropStressSegmenter`` head.

What IS implemented
-------------------
- Focal Tversky loss (Abraham & Khan 2018) — pure math, exact formula.
- AdamW + cosine LR + AMP train-loop skeleton with optional W&B / MLflow
  hooks gated behind cfg flags.

What is NOT yet implemented
---------------------------
- The dataset class body — pending dataset-format decision. Candidates:
    * **Agriculture-Vision** (UMN / Intelinair, 2020) — large-scale aerial
      farmland dataset with 9 anomaly classes (drydown, nutrient deficiency,
      water, weed cluster, etc.). Public license — confirm license tier
      before any training run.
    * **USDA NASS CropScape / quick-stats** for crop-type stratification
      labels (rather than per-pixel vigor labels).
    * **In-house corn / soybean Florida-Indiana set** — held-out-site test
      protocol on Indiana once Florida is in train.

License + provenance must be confirmed for every source before any training
run (cv-ml hard rule). See ``ml/cards/agriculture/crop_stress_segmenter.md``.

No ``if __name__ == "__main__"`` block — training is driven via a config
dict passed in from the orchestration layer; bare-script execution would
bypass our experiment-tracking conventions.
"""

import logging
import os
from pathlib import Path
from typing import Any, Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset

from ml.inference.agriculture.models.crop_stress_segmenter import (
    CropStressSegmenter,
)


logger = logging.getLogger(__name__)

CHECKPOINT_DIR = Path(__file__).resolve().parent / "checkpoints"


# --------------------------------------------------------------------------- #
# Dataset                                                                      #
# --------------------------------------------------------------------------- #


class CropStressDataset(Dataset):
    """Crop-stress segmentation dataset (npz-per-tile format).

    Each split directory under ``root`` contains ``tile_*.npz`` archives with
    an ``input`` (float32 (5, H, W) VI stack — NDVI, NDRE, GNDVI, SAVI, NIR)
    and ``target`` (uint8 (H, W) per-pixel vigor class 0-3) array. Matches
    the synthetic v1 generator at
    ``scripts/generate_agriculture_crop_stress_synthetic_dataset.py``; a
    real-data dataset (Agriculture-Vision-derived, customer captures, etc.)
    is expected to be baked into the same shape so this loader stays unchanged.

    Returns a dict ``{"input": FloatTensor (5,H,W), "target": LongTensor (H,W)}``
    — matches the dict-style batch convention the training loop expects.
    Per-tile input mean-subtraction is intentionally NOT applied: VIs are
    already mean-near-zero around vegetation baselines, and centring per-tile
    would obliterate the class-conditional value distinctions the model is
    learning to discriminate.
    """

    def __init__(self, root: str | os.PathLike, split: str = "train") -> None:
        self.root = Path(root)
        self.split = split
        split_dir = self.root / split
        if not split_dir.is_dir():
            raise FileNotFoundError(
                f"CropStressDataset: split directory not found: {split_dir}. "
                "Run scripts/generate_agriculture_crop_stress_synthetic_dataset.py first, "
                "or point root at a real dataset that follows the npz-per-tile "
                "shape (see model card for the format spec)."
            )
        self._index: list[Path] = sorted(split_dir.glob("tile_*.npz"))
        if not self._index:
            raise FileNotFoundError(
                f"CropStressDataset: no tile_*.npz files in {split_dir}"
            )

    def __len__(self) -> int:
        return len(self._index)

    def __getitem__(self, idx: int) -> dict[str, torch.Tensor]:
        path = self._index[idx]
        with np.load(path) as bundle:
            vi_stack = bundle["input"].astype("float32")     # (5, H, W)
            target = bundle["target"].astype("int64")        # (H, W)
        input_t = torch.from_numpy(vi_stack)                 # (5, H, W)
        target_t = torch.from_numpy(target)                  # (H, W) long
        return {"input": input_t, "target": target_t}


# --------------------------------------------------------------------------- #
# Loss — Focal Tversky (Abraham & Khan 2018)                                   #
# --------------------------------------------------------------------------- #


class FocalTverskyLoss(nn.Module):
    """Focal Tversky loss for class-imbalanced segmentation.

    Tversky index TI = TP / (TP + alpha*FN + beta*FP), with FT_loss
    = (1 - TI)^gamma. ``alpha > beta`` weights FN more heavily — well
    suited to detecting rare stress regions on a mostly-healthy field.

    Reference: Abraham & Khan, "A Novel Focal Tversky loss function with
    improved Attention U-Net for lesion segmentation," ISBI 2019.
    """

    def __init__(
        self,
        alpha: float = 0.7,
        beta: float = 0.3,
        gamma: float = 0.75,
        smooth: float = 1.0,
    ) -> None:
        super().__init__()
        self.alpha = alpha
        self.beta = beta
        self.gamma = gamma
        self.smooth = smooth

    def forward(
        self, logits: torch.Tensor, target: torch.Tensor
    ) -> torch.Tensor:
        """logits: ``(B, C, H, W)`` raw; target: ``(B, H, W)`` int64 in [0,C-1].

        Computes per-class FT loss, then mean-reduces over classes.
        """
        if logits.ndim != 4:
            raise ValueError(
                f"FocalTverskyLoss expected logits (B,C,H,W), got "
                f"{tuple(logits.shape)}"
            )
        n_classes = logits.shape[1]
        prob = F.softmax(logits, dim=1)
        target_onehot = F.one_hot(target.long(), num_classes=n_classes)
        # (B, H, W, C) -> (B, C, H, W)
        target_onehot = target_onehot.permute(0, 3, 1, 2).float()

        dims = (0, 2, 3)
        tp = (prob * target_onehot).sum(dim=dims)
        fn = ((1.0 - prob) * target_onehot).sum(dim=dims)
        fp = (prob * (1.0 - target_onehot)).sum(dim=dims)
        ti = (tp + self.smooth) / (
            tp + self.alpha * fn + self.beta * fp + self.smooth
        )
        ft = (1.0 - ti) ** self.gamma
        return ft.mean()


# --------------------------------------------------------------------------- #
# Training loop skeleton                                                       #
# --------------------------------------------------------------------------- #


def train(cfg: dict) -> None:
    """Real loop skeleton; dataset body is the missing piece.

    cfg keys (selected):
      ``data_root``, ``epochs``, ``batch_size``, ``lr``, ``weight_decay``,
      ``in_channels``, ``base_channels``, ``num_workers``, ``device``,
      ``checkpoint_dir``.

    Optional experiment-tracking keys (unified pattern, 2026-05-23):
      - ``use_mlflow``  (bool; gates MLflow opt-in)
      - ``mlflow_uri``  (str; optional MLflow tracking URI under the gate)
      - ``use_wandb``   (bool; gates W&B opt-in)
      - ``wandb_project`` (str; optional W&B project name; default
                          ``"tnv-agriculture-default"`` under the gate)

    Backward-compat bridge: cfg files that set ``mlflow_uri`` /
    ``wandb_project`` without the boolean gate are still accepted (the
    implicit opt-in is preserved) but a deprecation warning is logged.
    Remove the bridge after 2026-Q4 — see
    ``compliance/frameworks/cloud_service_governance.md`` §2.1.
    """
    device = torch.device(cfg.get("device", "cuda" if torch.cuda.is_available() else "cpu"))
    epochs = int(cfg.get("epochs", 30))
    batch_size = int(cfg.get("batch_size", 8))
    lr = float(cfg.get("lr", 3e-4))
    weight_decay = float(cfg.get("weight_decay", 1e-4))
    in_channels = int(cfg.get("in_channels", 5))
    base_channels = int(cfg.get("base_channels", 32))
    num_workers = int(cfg.get("num_workers", 4))
    ckpt_dir = Path(cfg.get("checkpoint_dir", CHECKPOINT_DIR))
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    # Experiment tracking — unified explicit-boolean opt-in pattern.
    # Backward-compatibility bridge (agriculture; remove after 2026-Q4):
    # operator cfg files that set the string key (mlflow_uri / wandb_project)
    # without the boolean gate (use_mlflow / use_wandb) still work, but a
    # deprecation warning is logged on every training run that uses the old
    # pattern. See compliance/frameworks/cloud_service_governance.md §2.1.
    if not cfg.get("use_mlflow") and cfg.get("mlflow_uri"):
        logger.warning(
            "[deprecated] cfg has 'mlflow_uri' but not 'use_mlflow'. "
            "Implicit MLflow opt-in via 'mlflow_uri' is deprecated; "
            "set use_mlflow=True explicitly. Continuing with implicit "
            "opt-in for backward compatibility."
        )
        use_mlflow_effective = True
    else:
        use_mlflow_effective = bool(cfg.get("use_mlflow"))

    if not cfg.get("use_wandb") and cfg.get("wandb_project"):
        logger.warning(
            "[deprecated] cfg has 'wandb_project' but not 'use_wandb'. "
            "Implicit W&B opt-in via 'wandb_project' is deprecated; "
            "set use_wandb=True explicitly. Continuing with implicit "
            "opt-in for backward compatibility."
        )
        use_wandb_effective = True
    else:
        use_wandb_effective = bool(cfg.get("use_wandb"))

    mlflow_run = None
    if use_mlflow_effective:
        try:
            import mlflow  # type: ignore[import-untyped]

            mlflow_uri = cfg.get("mlflow_uri")
            if mlflow_uri:
                mlflow.set_tracking_uri(mlflow_uri)
            mlflow_run = mlflow.start_run(run_name=cfg.get("run_name"))
            mlflow.log_params(
                {k: v for k, v in cfg.items() if isinstance(v, (int, float, str, bool))}
            )
        except ImportError:
            logger.warning("use_mlflow set but mlflow not installed; skipping")

    wandb_run = None
    if use_wandb_effective:
        try:
            import wandb  # type: ignore[import-untyped]

            wandb_project = cfg.get("wandb_project") or "tnv-agriculture-default"
            wandb_run = wandb.init(
                project=wandb_project,
                name=cfg.get("run_name"),
                config=cfg,
            )
        except ImportError:
            logger.warning("use_wandb set but wandb not installed; skipping")

    train_ds = CropStressDataset(cfg["data_root"], split="train")
    val_ds = CropStressDataset(cfg["data_root"], split="val")
    train_loader = DataLoader(
        train_ds, batch_size=batch_size, shuffle=True, num_workers=num_workers
    )
    val_loader = DataLoader(
        val_ds, batch_size=batch_size, shuffle=False, num_workers=num_workers
    )

    model = CropStressSegmenter(
        in_channels=in_channels, base_channels=base_channels
    ).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
    loss_fn = FocalTverskyLoss()
    scaler = torch.cuda.amp.GradScaler(enabled=device.type == "cuda")

    for epoch in range(epochs):
        model.train()
        train_loss_sum = 0.0
        train_count = 0
        for batch in train_loader:
            inputs = batch["input"].to(device)
            targets = batch["target"].to(device)
            optimizer.zero_grad(set_to_none=True)
            with torch.cuda.amp.autocast(enabled=device.type == "cuda"):
                out = model(inputs)
                loss = loss_fn(out["vigor_logits"], targets)
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
            train_loss_sum += float(loss.item()) * inputs.size(0)
            train_count += inputs.size(0)
        scheduler.step()

        # Val.
        model.eval()
        val_loss_sum = 0.0
        val_count = 0
        with torch.no_grad():
            for batch in val_loader:
                inputs = batch["input"].to(device)
                targets = batch["target"].to(device)
                out = model(inputs)
                val_loss_sum += float(
                    loss_fn(out["vigor_logits"], targets).item()
                ) * inputs.size(0)
                val_count += inputs.size(0)

        train_loss = train_loss_sum / max(train_count, 1)
        val_loss = val_loss_sum / max(val_count, 1)
        logger.info(
            "epoch=%d train_loss=%.4f val_loss=%.4f", epoch, train_loss, val_loss
        )
        if mlflow_run is not None:
            import mlflow  # type: ignore[import-untyped]

            mlflow.log_metrics(
                {"train_loss": train_loss, "val_loss": val_loss}, step=epoch
            )
        if wandb_run is not None:
            wandb_run.log(
                {"train_loss": train_loss, "val_loss": val_loss, "epoch": epoch}
            )

        torch.save(
            {"epoch": epoch, "state_dict": model.state_dict()},
            ckpt_dir / f"epoch_{epoch:03d}.pt",
        )

    if mlflow_run is not None:
        import mlflow  # type: ignore[import-untyped]

        mlflow.end_run()
    if wandb_run is not None:
        wandb_run.finish()


__all__ = ["CropStressDataset", "FocalTverskyLoss", "train"]
