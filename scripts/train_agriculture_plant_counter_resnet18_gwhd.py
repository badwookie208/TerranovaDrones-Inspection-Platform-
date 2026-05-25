from __future__ import annotations

"""
Train ``PlantCounterResNet18`` (ImageNet-pretrained ResNet-18 backbone +
upsample decoder + density head) on the GWHD-adapted density-map dataset
using the SAME count-aware MSE loss as the canonical 0.2.0 training.

Workstream context: 46th audit-doc follow-up. Last architectural quick-win
candidate after 5 prior architectural failures (3 per-instance + 2 Bayesian).

Promotion rule: if best-epoch count_mae < 1.130 (density-map canonical
baseline), write ``plant_counter-0.3.0-candidate.pt`` and report success.
Otherwise keep the random-init ``0.2.0-candidate`` canonical.

CC-BY 4.0 attribution discipline maintained per ADR-0006.
"""

import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.agriculture.models.plant_counter_resnet18 import (  # noqa: E402
    PlantCounterResNet18,
)
from ml.training.agriculture.plant_counter_train import PlantCountDataset  # noqa: E402
from scripts.adapt_gwhd_to_npz import (  # noqa: E402
    ATTRIBUTION_VERBATIM,
    CITATION,
    LICENSE_TEXT,
)

DATA_ROOT = (
    REPO_ROOT
    / "ml"
    / "training"
    / "agriculture"
    / "data"
    / "plant_counter_gwhd_v1"
)
CKPT_DIR = REPO_ROOT / "ml" / "training" / "agriculture" / "checkpoints"
CANDIDATE_NAME = "plant_counter-0.3.0-candidate.pt"
RUN_JSON = "training_run_resnet18.json"
DENSITY_MAP_BASELINE_COUNT_MAE = 1.130

DEFAULT_EPOCHS = 10
DEFAULT_BATCH_SIZE = 8
DEFAULT_LR = 1e-3
DEFAULT_WEIGHT_DECAY = 1e-4
LAMBDA_COUNT = 0.05  # matches the canonical 0.2.0 trainer (40th follow-up)


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _count_aware_loss(pred_density, gt_density, lam: float = LAMBDA_COUNT):
    """MSE on density map + lam * L1 on per-tile integrated count.

    Identical to the canonical 0.2.0 trainer; reproduced for single-file
    completeness.
    """
    density_mse = nn.functional.mse_loss(pred_density, gt_density)
    pred_count = pred_density.sum(dim=(1, 2, 3))
    gt_count = gt_density.sum(dim=(1, 2, 3))
    count_l1 = (pred_count - gt_count).abs().mean()
    return density_mse + lam * count_l1, density_mse.detach(), count_l1.detach()


@torch.no_grad()
def _evaluate(model, loader, device):
    model.eval()
    pred_counts: list[int] = []
    gt_counts: list[int] = []
    abs_errors: list[float] = []
    sq_errors: list[float] = []

    for batch in loader:
        inputs = batch["input"].to(device)
        density_gt = batch["density"].to(device)
        out = model(inputs)
        pred_sum = out["density_map"].sum(dim=(1, 2, 3)).cpu().numpy()
        gt_sum = density_gt.sum(dim=(1, 2, 3)).cpu().numpy()
        for ps, gs in zip(pred_sum, gt_sum):
            p_count = int(round(float(ps)))
            g_count = int(round(float(gs)))
            pred_counts.append(p_count)
            gt_counts.append(g_count)
            err = abs(p_count - g_count)
            abs_errors.append(float(err))
            sq_errors.append(float(err ** 2))

    mae = float(np.mean(abs_errors)) if abs_errors else 0.0
    rmse = float(np.sqrt(np.mean(sq_errors))) if sq_errors else 0.0
    return {
        "val_count_mae": mae,
        "val_count_rmse": rmse,
        "n_val_tiles": len(gt_counts),
        "gt_count_mean": float(np.mean(gt_counts)) if gt_counts else 0.0,
        "pred_count_mean": float(np.mean(pred_counts)) if pred_counts else 0.0,
    }


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("train_agriculture_plant_counter_resnet18_gwhd")

    if not DATA_ROOT.is_dir():
        logger.error(
            "Dataset not found at %s. Run scripts/adapt_gwhd_to_npz.py first.",
            DATA_ROOT,
        )
        return 2

    torch.manual_seed(42)
    np.random.seed(42)

    device = torch.device("cpu")
    epochs = DEFAULT_EPOCHS
    batch_size = DEFAULT_BATCH_SIZE
    lr = DEFAULT_LR
    weight_decay = DEFAULT_WEIGHT_DECAY

    train_ds = PlantCountDataset(DATA_ROOT, split="train")
    val_ds = PlantCountDataset(DATA_ROOT, split="val")
    if len(train_ds) == 0 or len(val_ds) == 0:
        logger.error(
            "Empty split(s): train=%d val=%d.",
            len(train_ds), len(val_ds),
        )
        return 1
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

    model = PlantCounterResNet18(in_channels=3, pretrained_backbone=True).to(device)
    n_params = sum(p.numel() for p in model.parameters())
    logger.info("model params total=%d", n_params)

    optimiser = torch.optim.AdamW(
        model.parameters(), lr=lr, weight_decay=weight_decay
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimiser, T_max=epochs
    )

    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    epoch_records: list[dict] = []
    best_val_count_mae = float("inf")
    best_ckpt_path: Path | None = None
    t0 = time.perf_counter()

    for epoch in range(epochs):
        ep_start = time.perf_counter()
        model.train()
        running_loss = 0.0
        running_density_mse = 0.0
        running_count_l1 = 0.0
        n_samples_seen = 0
        for batch in train_loader:
            inputs = batch["input"].to(device)
            density_gt = batch["density"].to(device)
            optimiser.zero_grad(set_to_none=True)
            out = model(inputs)
            loss, density_mse_t, count_l1_t = _count_aware_loss(
                out["density_map"], density_gt
            )
            loss.backward()
            optimiser.step()
            running_loss += float(loss.detach().cpu()) * inputs.size(0)
            running_density_mse += float(density_mse_t.cpu()) * inputs.size(0)
            running_count_l1 += float(count_l1_t.cpu()) * inputs.size(0)
            n_samples_seen += inputs.size(0)

        scheduler.step()
        train_loss = running_loss / max(n_samples_seen, 1)
        train_density_mse = running_density_mse / max(n_samples_seen, 1)
        train_count_l1 = running_count_l1 / max(n_samples_seen, 1)
        val_metrics = _evaluate(model, val_loader, device)
        lr_now = optimiser.param_groups[0]["lr"]
        ep_secs = time.perf_counter() - ep_start

        logger.info(
            "epoch=%d train_loss=%.6f (mse=%.6f count_l1=%.3f) "
            "val_count_mae=%.3f gt=%.2f pred=%.2f lr=%.2e secs=%.1f",
            epoch, train_loss, train_density_mse, train_count_l1,
            val_metrics["val_count_mae"],
            val_metrics["gt_count_mean"], val_metrics["pred_count_mean"],
            lr_now, ep_secs,
        )

        record = {
            "epoch": epoch,
            "train_loss": train_loss,
            "train_density_mse": train_density_mse,
            "train_count_l1": train_count_l1,
            "lr": lr_now,
            "epoch_secs": ep_secs,
            **val_metrics,
        }
        epoch_records.append(record)

        ckpt_path = CKPT_DIR / f"resnet18_epoch_{epoch:04d}.pt"
        torch.save(
            {"epoch": epoch, "model_state_dict": model.state_dict()},
            ckpt_path,
        )
        if val_metrics["val_count_mae"] < best_val_count_mae:
            best_val_count_mae = val_metrics["val_count_mae"]
            best_ckpt_path = ckpt_path

    wall_secs = time.perf_counter() - t0
    if best_ckpt_path is None:
        logger.error("no checkpoint produced")
        return 1

    if best_val_count_mae < DENSITY_MAP_BASELINE_COUNT_MAE:
        candidate_path = CKPT_DIR / CANDIDATE_NAME
        candidate_path.write_bytes(best_ckpt_path.read_bytes())
        logger.info(
            "candidate checkpoint written: %s (best_count_mae=%.3f < baseline=%.3f)",
            candidate_path, best_val_count_mae, DENSITY_MAP_BASELINE_COUNT_MAE,
        )
        promoted = True
    else:
        logger.warning(
            "best_count_mae=%.3f did NOT beat density-map baseline=%.3f — "
            "candidate NOT written; diagnostic checkpoints preserved at %s",
            best_val_count_mae, DENSITY_MAP_BASELINE_COUNT_MAE, best_ckpt_path,
        )
        promoted = False

    run_record = {
        "best_epoch": int(np.argmin([r["val_count_mae"] for r in epoch_records])),
        "best_count_mae": best_val_count_mae,
        "density_map_baseline_count_mae": DENSITY_MAP_BASELINE_COUNT_MAE,
        "promoted_to_candidate": promoted,
        "wall_clock_secs": wall_secs,
        "epochs": epoch_records,
        "data_root": str(DATA_ROOT),
        "device": "cpu",
        "batch_size": batch_size,
        "lr": lr,
        "weight_decay": weight_decay,
        "model": "PlantCounterResNet18 (ImageNet-pretrained ResNet-18 backbone + 5-stage upsample decoder + density head)",
        "model_total_params": n_params,
        "loss": f"MSE(density) + {LAMBDA_COUNT} * L1(integrated_count) — count-aware",
        "lambda_count": LAMBDA_COUNT,
        "training_data_kind": (
            "plant_counter_gwhd_v1 (GWHD 2021 adapted via "
            "scripts/adapt_gwhd_to_npz.py per ADR-0006)"
        ),
        "attribution_verbatim_cc_by_4_0": ATTRIBUTION_VERBATIM,
        "citation": CITATION,
        "license": LICENSE_TEXT,
    }
    run_json = CKPT_DIR / RUN_JSON
    run_json.write_text(json.dumps(run_record, indent=2))
    logger.info("run summary: %s", run_json)
    logger.info("wall-clock: %.1f s", wall_secs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
