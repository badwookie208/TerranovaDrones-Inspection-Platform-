from __future__ import annotations

"""
Train the density-map ``PlantCounter`` head with **Bayesian Loss for
Crowd Count Estimation with Point Supervision** (Liu et al. 2019) on the
GWHD-adapted dataset.

Background
----------
The density-map architecture has a count_mae=1.130 ceiling under the
count-aware MSE + L1 loss (per the 40th audit-doc follow-up).
Post-hoc calibration didn't help (41st follow-up).
Per-instance Hungarian-matching was back-burnered after three failed runs
(42nd-44th follow-ups; vanilla BCE has a knife-edge λ; focal loss
required for production but out of scope for now).

Bayesian Loss reformulates the problem to use raw POINT annotations
(no Gaussian density-map smoothing at the data-prep step). For each GT
point z_n, the loss enforces that the expected predicted-density mass
within a neighbourhood of z_n equals 1. A background term pushes density
to 0 in regions far from any GT point.

Reference: Liu et al. (2019) "Bayesian Loss for Crowd Count Estimation
with Point Supervision". CVPR 2019.
https://arxiv.org/abs/1908.03684

Architecture: SAME density-map ``PlantCounter`` (in_channels=3,
base_channels=32). Only the LOSS is new.

Dataset: ``plant_counter_points_v1`` — already on disk from the
per-instance workstream; has the GT POINTS Bayesian loss needs.

Promotion rule: if best-epoch count_mae < 1.130 (the density-map
canonical baseline), write
``plant_counter-0.3.0-candidate.pt`` and report success. Otherwise
keep registry at 0.2.0-candidate (count-aware-loss canonical).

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

from ml.inference.agriculture.models.plant_counter import PlantCounter  # noqa: E402
from scripts.adapt_gwhd_to_npz import (  # noqa: E402
    ATTRIBUTION_VERBATIM,
    CITATION,
    LICENSE_TEXT,
)
from scripts.train_agriculture_plant_counter_points_gwhd import (  # noqa: E402
    PointPlantCountDataset,
    collate_points,
)

DATA_ROOT = (
    REPO_ROOT
    / "ml"
    / "training"
    / "agriculture"
    / "data"
    / "plant_counter_points_v1"
)
CKPT_DIR = REPO_ROOT / "ml" / "training" / "agriculture" / "checkpoints"
CANDIDATE_NAME = "plant_counter-0.3.0-candidate.pt"
BAYESIAN_RUN_JSON = "training_run_bayesian.json"
DENSITY_MAP_BASELINE_COUNT_MAE = 1.130

DEFAULT_EPOCHS = 10
DEFAULT_BATCH_SIZE = 8
DEFAULT_LR = 1e-3
DEFAULT_WEIGHT_DECAY = 1e-4

# Bayesian loss hyperparameters (Liu et al. 2019).
# sigma_point: Gaussian-kernel sigma in pixels. Liu et al. use ~8 for crowd
# scenes at ~640x640; for GWHD wheat heads at 256x256 we use 8 px which
# matches typical wheat-head spread.
SIGMA_POINT_PX = 8.0
# Background log-weight: equivalent to treating the background as a
# point at distance ~3*sigma from any pixel. Lower => more density
# allowed in non-plant regions; higher => stricter background.
BG_LOG_WEIGHT = -((3.0 * SIGMA_POINT_PX) ** 2) / (2.0 * SIGMA_POINT_PX ** 2)


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _bayesian_loss(
    pred_density: torch.Tensor,
    points_padded: torch.Tensor,
    mask: torch.Tensor,
    sigma: float = SIGMA_POINT_PX,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Bayesian Loss for Crowd Count Estimation with Point Supervision.

    Parameters
    ----------
    pred_density: (B, 1, H, W) — predicted density map (non-negative)
    points_padded: (B, max_N, 2) — (x, y) coords, padded with NaN
    mask: (B, max_N) bool — True for real points, False for pad slots
    sigma: Gaussian kernel std in pixels

    Returns: (total_loss, fg_loss, bg_loss) — scalars
    """
    B, _, H, W = pred_density.shape
    device = pred_density.device

    # Pixel coordinate grid (H, W, 2) — column = x, row = y.
    # Adapter convention: points[..., 0] is x (column), points[..., 1] is y (row).
    y_grid = torch.arange(H, dtype=torch.float32, device=device).view(H, 1).expand(H, W)
    x_grid = torch.arange(W, dtype=torch.float32, device=device).view(1, W).expand(H, W)
    pixel_xy = torch.stack([x_grid, y_grid], dim=-1)  # (H, W, 2)

    two_sigma_sq = 2.0 * sigma * sigma

    total_fg = torch.zeros((), device=device)
    total_bg = torch.zeros((), device=device)

    for b in range(B):
        d = pred_density[b, 0]  # (H, W)
        m = mask[b]              # (max_N,)
        n_pts = int(m.sum().item())

        if n_pts == 0:
            # All density should be zero in this tile.
            total_bg = total_bg + d.sum()
            continue

        pts = points_padded[b, :n_pts]  # (n_pts, 2)

        # Compute log-weights per (pixel, point).
        diffs = pixel_xy.unsqueeze(2) - pts.view(1, 1, n_pts, 2)  # (H, W, n_pts, 2)
        sq_dist = (diffs ** 2).sum(dim=-1)                        # (H, W, n_pts)
        log_w_fg = -sq_dist / two_sigma_sq                        # (H, W, n_pts)

        # Background "label" with constant log-weight.
        log_w_bg = torch.full((H, W, 1), BG_LOG_WEIGHT, device=device, dtype=log_w_fg.dtype)

        # Concatenate FG and BG, softmax across the label axis.
        log_w = torch.cat([log_w_fg, log_w_bg], dim=-1)           # (H, W, n_pts+1)
        posterior = torch.softmax(log_w, dim=-1)                  # (H, W, n_pts+1)

        # Expected mass per label.
        d_exp = d.unsqueeze(-1)                                   # (H, W, 1)
        expected = (posterior * d_exp).sum(dim=(0, 1))            # (n_pts+1,)
        expected_fg = expected[:n_pts]
        expected_bg = expected[n_pts]

        # FG: each point should "own" 1 unit of mass.
        total_fg = total_fg + (1.0 - expected_fg).abs().sum()
        # BG: background mass should be 0.
        total_bg = total_bg + expected_bg.abs()

    # Normalise by batch.
    total_fg = total_fg / max(1, B)
    total_bg = total_bg / max(1, B)
    return total_fg + total_bg, total_fg, total_bg


@torch.no_grad()
def _evaluate(
    model: PlantCounter,
    loader: DataLoader,
    device: torch.device,
) -> dict:
    model.eval()
    pred_counts: list[int] = []
    gt_counts: list[int] = []
    abs_errors: list[float] = []
    sq_errors: list[float] = []

    for batch in loader:
        inputs = batch["input"].to(device)
        gt_n = batch["n_points"].cpu().numpy()

        out = model(inputs)
        pred_sum = out["density_map"].sum(dim=(1, 2, 3)).cpu().numpy()
        for ps, gs in zip(pred_sum, gt_n):
            p_count = int(round(float(ps)))
            g_count = int(gs)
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
    logger = logging.getLogger("train_agriculture_plant_counter_bayesian_gwhd")

    if not DATA_ROOT.is_dir():
        logger.error(
            "Dataset not found at %s. Run scripts/adapt_gwhd_to_npz_points.py first.",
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

    train_ds = PointPlantCountDataset(DATA_ROOT, split="train")
    val_ds = PointPlantCountDataset(DATA_ROOT, split="val")
    if len(train_ds) == 0 or len(val_ds) == 0:
        logger.error(
            "Empty split(s): train=%d val=%d. Run the points adapter first.",
            len(train_ds), len(val_ds),
        )
        return 1
    logger.info(
        "datasets ready: train=%d tiles, val=%d tiles",
        len(train_ds), len(val_ds),
    )

    train_loader = DataLoader(
        train_ds, batch_size=batch_size, shuffle=True, num_workers=0,
        collate_fn=collate_points,
    )
    val_loader = DataLoader(
        val_ds, batch_size=batch_size, shuffle=False, num_workers=0,
        collate_fn=collate_points,
    )

    # SAME density-map architecture as the canonical run.
    model = PlantCounter(in_channels=3, base_channels=32).to(device)

    # Warm-start from the 0.2.0-candidate (count-aware-MSE) weights.
    # The first Bayesian-loss attempt (without warm-start) collapsed to
    # predict-zero by epoch 1 because the bg-term penalty drove output
    # below the ReLU threshold and killed gradient. Loading the
    # count-aware-MSE checkpoint (which already produces realistic
    # non-zero density) avoids the dead-ReLU trap; Bayesian loss can
    # then refine.
    canonical_ckpt = CKPT_DIR / "plant_counter-0.2.0-candidate.pt"
    if canonical_ckpt.exists():
        state = torch.load(canonical_ckpt, weights_only=True, map_location=device)
        model.load_state_dict(state["model_state_dict"])
        logger.info("warm-started from canonical checkpoint: %s", canonical_ckpt)
    else:
        logger.warning(
            "canonical checkpoint not found at %s; training from random init",
            canonical_ckpt,
        )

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
        running_fg = 0.0
        running_bg = 0.0
        n_samples_seen = 0
        for batch in train_loader:
            inputs = batch["input"].to(device)
            points_padded = batch["points"].to(device)
            mask = batch["mask"].to(device)
            optimiser.zero_grad(set_to_none=True)
            out = model(inputs)
            loss, fg, bg = _bayesian_loss(
                out["density_map"], points_padded, mask, sigma=SIGMA_POINT_PX
            )
            loss.backward()
            optimiser.step()
            running_loss += float(loss.detach().cpu()) * inputs.size(0)
            running_fg += float(fg.detach().cpu()) * inputs.size(0)
            running_bg += float(bg.detach().cpu()) * inputs.size(0)
            n_samples_seen += inputs.size(0)

        scheduler.step()
        train_loss = running_loss / max(n_samples_seen, 1)
        train_fg = running_fg / max(n_samples_seen, 1)
        train_bg = running_bg / max(n_samples_seen, 1)
        val_metrics = _evaluate(model, val_loader, device)
        lr_now = optimiser.param_groups[0]["lr"]
        ep_secs = time.perf_counter() - ep_start

        logger.info(
            "epoch=%d train_loss=%.4f (fg=%.4f bg=%.4f) val_count_mae=%.3f "
            "gt=%.2f pred=%.2f lr=%.2e secs=%.1f",
            epoch, train_loss, train_fg, train_bg,
            val_metrics["val_count_mae"],
            val_metrics["gt_count_mean"], val_metrics["pred_count_mean"],
            lr_now, ep_secs,
        )

        record = {
            "epoch": epoch,
            "train_loss": train_loss,
            "train_fg": train_fg,
            "train_bg": train_bg,
            "lr": lr_now,
            "epoch_secs": ep_secs,
            **val_metrics,
        }
        epoch_records.append(record)

        ckpt_path = CKPT_DIR / f"bayesian_epoch_{epoch:04d}.pt"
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

    # Promotion rule.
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
        "model": "PlantCounter(in_channels=3, base_channels=32) — same density-map architecture as 0.2.0-candidate",
        "loss": "Bayesian Loss for Crowd Count Estimation with Point Supervision (Liu et al. 2019)",
        "sigma_point_px": SIGMA_POINT_PX,
        "bg_log_weight": BG_LOG_WEIGHT,
        "training_data_kind": (
            "plant_counter_points_v1 (GWHD 2021 adapted via "
            "scripts/adapt_gwhd_to_npz_points.py per ADR-0006; reused from the "
            "per-instance workstream)"
        ),
        "attribution_verbatim_cc_by_4_0": ATTRIBUTION_VERBATIM,
        "citation": CITATION,
        "license": LICENSE_TEXT,
    }
    run_json = CKPT_DIR / BAYESIAN_RUN_JSON
    run_json.write_text(json.dumps(run_record, indent=2))
    logger.info("run summary: %s", run_json)
    logger.info("wall-clock: %.1f s", wall_secs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
