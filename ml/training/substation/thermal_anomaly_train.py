from __future__ import annotations

"""
Training scaffold for the substation thermal-anomaly bias-correction head.

What IS implemented:
  - MSE loss on per-component ΔT predictions.
  - Training-loop skeleton (AdamW + cosine LR + checkpoint dir).
  - Optional MLflow / W&B hooks gated behind cfg flags.
  - A small linear "bias-correction head" that overrides the rule-based
    detector's per-class ΔT estimate.

Dataset format (landed 2026-05-23, see ADR-0002):
  - Per-sample ``.npz`` tiles under
    ``<data_root>/<split>/tile_*.npz`` with three arrays:
      * ``features``           — float32[FEATURE_DIM = 19]
      * ``target``             — float32 scalar (GT corrected ΔT_phase_c)
      * ``severity_class_id``  — int64 scalar (NETA tier 0..4, QC field)
  - The synthetic generator at
    ``scripts/generate_substation_thermal_anomaly_synthetic_dataset.py``
    produces 800 train + 200 val samples with realistic class imbalance
    (45 % none / 30 % monitor / 15 % minor / 7 % major / 3 % critical).
  - Synthetic-only -> the head trained on this dataset reaches
    ``-candidate`` stage; ``-shadow`` / ``-prod`` still require real
    utility O&M records keyed by bay + date + SCADA load context
    (compliance + utility data-sharing agreements own the next step).

What the rule-based detector remains responsible for
----------------------------------------------------
The ``ThermalAnomalyDetector`` in ``ml/inference/substation/models/
thermal_anomaly_detector.py`` STAYS rule-based for the severity tiering
itself. The learned piece trained here is a small per-class ΔT
bias-correction layer — it adjusts the raw ΔT value (NOT the tier
boundaries) before the NETA bucketing rule is applied. The intent is:

  - Compensate for systematic two-pass-ε-approximation residual error.
  - Compensate for systematic phase-reference selection bias (the
    scaffold heuristic picks the next-highest same-class peer; the
    learned head can prefer geometric peers when available).

The tier boundaries themselves are NETA-table-anchored and the
``compliance`` agent owns any deviation — do NOT learn the tier
boundaries.

No ``if __name__ == "__main__"`` block — training is driven via a config
dict from the orchestration layer.
"""

import logging
import os
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset


logger = logging.getLogger(__name__)

CHECKPOINT_DIR = Path(__file__).resolve().parent / "checkpoints" / "thermal_anomaly"


# --------------------------------------------------------------------------- #
# Bias correction head                                                          #
# --------------------------------------------------------------------------- #


class ThermalAnomalyBiasCorrectionHead(nn.Module):
    """Tiny per-class linear ΔT bias-correction model.

    Input features (per component pair):
      - ``raw_delta_t_phase_c``       (scalar)
      - ``peak_temp_c``               (scalar)
      - ``phase_reference_temp_c``    (scalar)
      - ``ambient_air_c``             (scalar)
      - ``load_percent``              (scalar; None encoded as 0)
      - ``inspection_load_class``     (one-hot, 4)
      - ``component_class``           (one-hot, 10)
    Total feature dim = 5 + 4 + 10 = 19.

    Output: corrected ΔT_phase_c (scalar). The downstream rule-based
    NETA bucketing in ``ml/inference/substation/models/thermal_anomaly
    _detector.py`` consumes this corrected value unchanged.
    """

    FEATURE_DIM: int = 19

    def __init__(self, hidden: int = 16) -> None:
        super().__init__()
        self.fc1 = nn.Linear(self.FEATURE_DIM, hidden)
        self.fc2 = nn.Linear(hidden, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if x.ndim != 2 or x.shape[1] != self.FEATURE_DIM:
            raise ValueError(
                f"ThermalAnomalyBiasCorrectionHead expected (B,"
                f" {self.FEATURE_DIM}), got {tuple(x.shape)}"
            )
        h = torch.relu(self.fc1(x))
        return self.fc2(h).squeeze(-1)


# --------------------------------------------------------------------------- #
# Dataset                                                                      #
# --------------------------------------------------------------------------- #


class SubstationThermalAnomalyDataset(Dataset):
    """Substation thermal-anomaly bias-correction training dataset.

    Format (landed 2026-05-23, see ADR-0002): per-sample ``.npz`` tiles at
    ``<root>/<split>/tile_*.npz`` written by
    ``scripts/generate_substation_thermal_anomaly_synthetic_dataset.py``.

    Each tile carries three arrays:

      * ``features`` : float32 of shape ``(FEATURE_DIM,) = (19,)`` matching
        ``ThermalAnomalyBiasCorrectionHead.FEATURE_DIM``. Layout is
        documented in the generator's module docstring and the head's
        docstring (5 raw scalars + 4-way load-class one-hot + 10-way
        component-class one-hot).
      * ``target`` : float32 scalar — the GT corrected
        ``delta_t_phase_c`` the head should regress toward.
      * ``severity_class_id`` : int64 scalar in [0..4] — QC metadata
        + future class-imbalance reweighting input; matches the NETA
        Table 100.18 fused-tier index in
        ``ml/inference/substation/config.py`` (``NETA_SEVERITY_TIERS``).
        Not consumed by the current MSE train loop; kept on-disk for
        eval slicing + a future focal-tversky reweighting per the brief.

    The train loop unpacks ``(features, target)`` from
    ``__getitem__``; the third array is available via the optional
    :func:`get_severity_class_id` method for eval / sampler hooks.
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

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, torch.Tensor]:
        path = self._index[idx]
        with np.load(path) as bundle:
            feats = np.asarray(bundle["features"], dtype=np.float32)
            target = np.asarray(bundle["target"], dtype=np.float32)
        if feats.shape != (ThermalAnomalyBiasCorrectionHead.FEATURE_DIM,):
            raise ValueError(
                f"SubstationThermalAnomalyDataset: bad features shape "
                f"{feats.shape!r} at {path!s} — expected "
                f"({ThermalAnomalyBiasCorrectionHead.FEATURE_DIM},)"
            )
        return (
            torch.from_numpy(feats),
            torch.tensor(float(target), dtype=torch.float32),
        )

    def get_severity_class_id(self, idx: int) -> int:
        """Return the per-sample severity_class_id (QC + future reweighting).

        Not invoked by the current MSE train loop; provided so eval +
        sampler hooks can do class-stratified analyses without re-reading
        the npz file twice.
        """
        path = self._index[idx]
        with np.load(path) as bundle:
            return int(bundle["severity_class_id"])


# --------------------------------------------------------------------------- #
# Loss                                                                         #
# --------------------------------------------------------------------------- #


def delta_t_mse(pred: torch.Tensor, target: torch.Tensor) -> torch.Tensor:
    """Mean squared error on per-component ΔT predictions.

    MSE rather than L1 because NETA tier boundaries are evenly spaced on
    a log-ish-but-not-quite scale; quadratic penalty over-weights the
    high-tier misses (where misclassifying critical as major is more
    expensive), which is the right bias for a utility-O&M use case.
    """
    return torch.nn.functional.mse_loss(pred, target)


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
    mlflow.set_experiment(
        cfg.get("mlflow_experiment", "tnv-substation-thermal-anomaly")
    )
    return mlflow.start_run()


def train(cfg: dict) -> None:
    """Run a training loop for ``ThermalAnomalyBiasCorrectionHead``.

    ``cfg`` keys (required):
      - ``data_root``     : path to dataset root
      - ``epochs``        : int
      - ``batch_size``    : int
      - ``lr``            : float
      - ``device``        : "cuda" | "cpu"

    Optional:
      - ``use_wandb``         (bool; gates W&B opt-in)
      - ``wandb_project``     (str; optional W&B project name; default
                               ``"tnv-substation-default"`` under the gate)
      - ``use_mlflow``        (bool; gates MLflow opt-in)
      - ``mlflow_uri``        (str; optional MLflow tracking URI under the gate)
      - ``checkpoint_every``  (int, epochs)
      - ``num_workers``       (int; defaults 4)
      - ``weight_decay``      (float; defaults 1e-4)
      - ``hidden``            (int; defaults 16)
    """
    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    device = torch.device(cfg["device"])
    epochs = int(cfg["epochs"])

    train_ds = SubstationThermalAnomalyDataset(cfg["data_root"], split="train")
    val_ds = SubstationThermalAnomalyDataset(cfg["data_root"], split="val")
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

    model = ThermalAnomalyBiasCorrectionHead(
        hidden=int(cfg.get("hidden", 16))
    ).to(device)
    optimiser = torch.optim.AdamW(
        model.parameters(),
        lr=float(cfg["lr"]),
        weight_decay=float(cfg.get("weight_decay", 1e-4)),
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimiser, T_max=epochs
    )

    wandb_run = _maybe_init_wandb(cfg)
    mlflow_run = _maybe_start_mlflow(cfg)

    try:
        for epoch in range(epochs):
            model.train()
            running_loss = 0.0
            n_batches = 0
            for batch in train_loader:
                inputs, targets = batch
                inputs = inputs.to(device, non_blocking=True)
                targets = targets.to(device, non_blocking=True)

                optimiser.zero_grad(set_to_none=True)
                pred = model(inputs)
                loss = delta_t_mse(pred, targets)
                loss.backward()
                optimiser.step()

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
                    pred = model(inputs)
                    val_loss += float(delta_t_mse(pred, targets).detach().cpu())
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
    "ThermalAnomalyBiasCorrectionHead",
    "SubstationThermalAnomalyDataset",
    "delta_t_mse",
    "train",
]
