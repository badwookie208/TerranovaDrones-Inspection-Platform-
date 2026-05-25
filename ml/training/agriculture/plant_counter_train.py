from __future__ import annotations

"""
Training scaffold for the agriculture ``PlantCounter`` head.

What IS implemented
-------------------
- MSE loss on the density-map output (the standard treatment for
  density-map regression on plant- / crowd-counting tasks).
- AdamW + cosine LR + AMP train-loop skeleton with optional W&B / MLflow
  hooks gated behind cfg flags.

Dataset format (landed 2026-05-23, see ADR-0003)
------------------------------------------------
- Per-tile ``.npz`` files under ``<data_root>/<split>/tile_*.npz`` with:
    * ``input``          — float32[3, H, W] RGB in [0, 1]
    * ``density``        — float32[1, H, W] Gaussian-kernel density map
    * ``plant_count_gt`` — int64 scalar (QC field;
                            ``round(sum(density)) == plant_count_gt``)
- Synthetic generator:
  ``scripts/generate_agriculture_plant_counter_synthetic_dataset.py``
  (800 train + 200 val 256x256 tiles; plant counts log-normal-distributed
  in [0, 200]).
- Synthetic-only -> the head trained on this dataset reaches
  ``-candidate`` stage; ``-shadow`` / ``-prod`` still require real
  labelled UAV captures (TerraSentia / UAV-PlantCounting derivatives,
  properly licensed) per the model card.

License + provenance must be confirmed for every real source before any
training run advances past ``-candidate``. See
``ml/cards/agriculture/plant_counter.md``.

No ``if __name__ == "__main__"`` block.
"""

import logging
import os
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset

from ml.inference.agriculture.models.plant_counter import PlantCounter


logger = logging.getLogger(__name__)

CHECKPOINT_DIR = Path(__file__).resolve().parent / "checkpoints"


# --------------------------------------------------------------------------- #
# Dataset                                                                      #
# --------------------------------------------------------------------------- #


class PlantCountDataset(Dataset):
    """Plant-counter density-map training dataset.

    Format (landed 2026-05-23, see ADR-0003): per-tile ``.npz`` files at
    ``<root>/<split>/tile_*.npz`` written by
    ``scripts/generate_agriculture_plant_counter_synthetic_dataset.py``.

    Each tile carries three arrays:

      * ``input``          : float32 of shape ``(3, H, W)`` — RGB tile
        in [0, 1]. Channel order = (red, green, blue), matching the
        canonical RGB band order ``PlantCounter.predict`` consumes from
        the per-band dict.
      * ``density``        : float32 of shape ``(1, H, W)`` — sum of
        normalised 2D Gaussians at each plant centroid. The dataset's
        per-tile invariant is ``round(sum(density)) == plant_count_gt``.
      * ``plant_count_gt`` : int64 scalar — number of plant centroids
        sampled. QC field; the model itself learns from ``density``
        and the inference adapter integrates the density map back to
        per-row / per-tile counts.

    ``__getitem__`` returns the ``{"input": ..., "density": ...}`` dict
    shape the train loop indexes; ``plant_count_gt`` is available via
    :func:`get_plant_count_gt` for eval / sampler hooks.
    """

    def __init__(self, root: str | os.PathLike, split: str = "train") -> None:
        self.root = Path(root)
        self.split = split
        split_dir = self.root / split
        if split_dir.is_dir():
            self._index: list[Path] = sorted(split_dir.glob("tile_*.npz"))
        else:
            self._index = []

    def __len__(self) -> int:
        return len(self._index)

    def __getitem__(self, idx: int) -> dict[str, torch.Tensor]:
        path = self._index[idx]
        with np.load(path) as bundle:
            rgb = np.asarray(bundle["input"], dtype=np.float32)
            density = np.asarray(bundle["density"], dtype=np.float32)
        if rgb.ndim != 3 or rgb.shape[0] != 3:
            raise ValueError(
                f"PlantCountDataset: bad input shape {rgb.shape!r} at "
                f"{path!s} — expected (3, H, W)"
            )
        if density.ndim != 3 or density.shape[0] != 1:
            raise ValueError(
                f"PlantCountDataset: bad density shape {density.shape!r} at "
                f"{path!s} — expected (1, H, W)"
            )
        if density.shape[1:] != rgb.shape[1:]:
            raise ValueError(
                f"PlantCountDataset: input/density spatial mismatch "
                f"{rgb.shape[1:]} vs {density.shape[1:]} at {path!s}"
            )
        return {
            "input": torch.from_numpy(rgb),
            "density": torch.from_numpy(density),
        }

    def get_plant_count_gt(self, idx: int) -> int:
        """Return the ground-truth plant count for tile ``idx`` (QC field)."""
        path = self._index[idx]
        with np.load(path) as bundle:
            return int(bundle["plant_count_gt"])


# --------------------------------------------------------------------------- #
# Training loop skeleton                                                       #
# --------------------------------------------------------------------------- #


def train(cfg: dict) -> None:
    """Real loop skeleton; dataset body is the missing piece.

    Optional experiment-tracking keys (unified pattern, 2026-05-23):
      - ``use_mlflow``  (bool; gates MLflow opt-in)
      - ``mlflow_uri``  (str; optional MLflow tracking URI under the gate)
      - ``use_wandb``   (bool; gates W&B opt-in)
      - ``wandb_project`` (str; optional W&B project name; default
                          ``"tnv-agriculture-default"`` under the gate)

    Backward-compat bridge: cfg files that set ``mlflow_uri`` /
    ``wandb_project`` without the boolean gate are still accepted but a
    deprecation warning is logged. Remove the bridge after 2026-Q4 — see
    ``compliance/frameworks/cloud_service_governance.md`` §2.1.
    """
    device = torch.device(cfg.get("device", "cuda" if torch.cuda.is_available() else "cpu"))
    epochs = int(cfg.get("epochs", 50))
    batch_size = int(cfg.get("batch_size", 8))
    lr = float(cfg.get("lr", 1e-4))
    weight_decay = float(cfg.get("weight_decay", 1e-4))
    in_channels = int(cfg.get("in_channels", 3))
    base_channels = int(cfg.get("base_channels", 32))
    num_workers = int(cfg.get("num_workers", 4))
    ckpt_dir = Path(cfg.get("checkpoint_dir", CHECKPOINT_DIR))
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    # Unified explicit-boolean opt-in pattern (2026-05-23).
    # Backward-compatibility bridge (agriculture; remove after 2026-Q4):
    # operator cfg files that set the string key without the boolean gate
    # still work, but a deprecation warning is logged. See
    # compliance/frameworks/cloud_service_governance.md §2.1.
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

    train_ds = PlantCountDataset(cfg["data_root"], split="train")
    val_ds = PlantCountDataset(cfg["data_root"], split="val")
    train_loader = DataLoader(
        train_ds, batch_size=batch_size, shuffle=True, num_workers=num_workers
    )
    val_loader = DataLoader(
        val_ds, batch_size=batch_size, shuffle=False, num_workers=num_workers
    )

    model = PlantCounter(
        in_channels=in_channels, base_channels=base_channels
    ).to(device)
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=lr, weight_decay=weight_decay
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
    loss_fn = nn.MSELoss()
    scaler = torch.cuda.amp.GradScaler(enabled=device.type == "cuda")

    for epoch in range(epochs):
        model.train()
        train_loss_sum = 0.0
        train_count = 0
        for batch in train_loader:
            inputs = batch["input"].to(device)
            density_gt = batch["density"].to(device)
            optimizer.zero_grad(set_to_none=True)
            with torch.cuda.amp.autocast(enabled=device.type == "cuda"):
                out = model(inputs)
                loss = loss_fn(out["density_map"], density_gt)
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
            train_loss_sum += float(loss.item()) * inputs.size(0)
            train_count += inputs.size(0)
        scheduler.step()

        model.eval()
        val_loss_sum = 0.0
        val_count = 0
        with torch.no_grad():
            for batch in val_loader:
                inputs = batch["input"].to(device)
                density_gt = batch["density"].to(device)
                out = model(inputs)
                val_loss_sum += float(
                    loss_fn(out["density_map"], density_gt).item()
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


__all__ = ["PlantCountDataset", "train"]
