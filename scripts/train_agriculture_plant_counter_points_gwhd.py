"""
Train ``PointPlantCounter`` on the GWHD point-detection adapted dataset.

Produces a candidate checkpoint at::

    ml/training/agriculture/checkpoints/plant_counter_points-0.1.0-candidate.pt

if and only if the best epoch's ``integrated_count_mae`` beats the density-
map baseline (1.130 per ``ml/cards/agriculture/plant_counter.md``).
Otherwise the candidate-naming file is NOT written and the runs land at
``plant_counter_points_epoch_*.pt`` for diagnostic value only.

Architectural rationale
-----------------------
Density-map regression has plateaued at count_mae=1.130 on the GWHD
val split, and post-hoc calibration did not help (per the 41st audit-doc
follow-up). The hypothesis is that per-instance point detection with
optimal-transport (Hungarian) matching will beat density-map regression
because it does not suffer from the overlapping-canopy mass-sharing
problem. This script tests that hypothesis.

CC-BY 4.0 attribution discipline
--------------------------------
Per ADR-0006, every derived artefact carries the David et al. (2020)
citation verbatim. The ``training_run.json`` summary written here
includes the verbatim attribution paragraph identical to the density-map
sibling.

Run::

    python scripts/train_agriculture_plant_counter_points_gwhd.py
"""
from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from scipy.optimize import linear_sum_assignment
from torch.utils.data import DataLoader, Dataset

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.agriculture.models.plant_counter_points import (  # noqa: E402
    PointPlantCounter,
)
from scripts.adapt_gwhd_to_npz_points import (  # noqa: E402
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
    / "plant_counter_points_v1"
)
CKPT_DIR = REPO_ROOT / "ml" / "training" / "agriculture" / "checkpoints"
CANDIDATE_NAME = "plant_counter_points-0.1.0-candidate.pt"
DENSITY_BASELINE_COUNT_MAE = 1.130  # ml/cards/agriculture/plant_counter.md

DEFAULT_EPOCHS = 10
DEFAULT_BATCH_SIZE = 8
DEFAULT_LR = 1e-3
DEFAULT_WEIGHT_DECAY = 1e-4

# Cost-matrix weights for Hungarian matching.
# cost[i, j] = LAMBDA_XY * ||pred_xy_i - gt_xy_j||_2 + LAMBDA_SCORE * (1 - pred_score_i)
LAMBDA_XY_COST = 1.0
LAMBDA_SCORE_COST = 5.0

# Loss-term weights (separate from cost-matrix weights; common DETR pattern).
LAMBDA_XY_LOSS = 1.0
LAMBDA_SCORE_LOSS = 1.0
LAMBDA_NO_OBJECT = 5.0  # bumped 0.5 -> 5.0 on 2026-05-24 per 43rd-follow-up
# diagnosis: force-balance at sigmoid=0.015 needs unmatched pull > matched pull
# to drive scores DOWN. Computed: matched ≈ 0.0148/query, unmatched at λ=0.5
# was 0.0074 (2× too weak). At λ=5.0, unmatched ≈ 0.0739 = 5× matched →
# net downward drift expected.

# Architecture knobs.
N_QUERY = 200
D_QUERY = 64
N_HEADS = 4
SCORE_THRESHOLD = 0.5


# --------------------------------------------------------------------------- #
# Dataset                                                                      #
# --------------------------------------------------------------------------- #


class PointPlantCountDataset(Dataset):
    """Per-tile point-detection dataset reading the v1 .npz layout."""

    def __init__(self, root: Path, split: str = "train") -> None:
        self.root = Path(root)
        self.split = split
        split_dir = self.root / split
        if split_dir.is_dir():
            self._index = sorted(split_dir.glob("tile_*.npz"))
        else:
            self._index = []

    def __len__(self) -> int:
        return len(self._index)

    def __getitem__(self, idx: int) -> dict:
        path = self._index[idx]
        with np.load(path) as bundle:
            rgb = np.asarray(bundle["input"], dtype=np.float32)
            points = np.asarray(bundle["points"], dtype=np.float32)
            n_points = int(bundle["n_points"])
        if rgb.ndim != 3 or rgb.shape[0] != 3:
            raise ValueError(
                f"PointPlantCountDataset: bad input shape {rgb.shape!r} "
                f"at {path!s}"
            )
        if points.ndim != 2 or points.shape[1] != 2:
            # Allow empty (0, 2).
            if not (points.ndim == 2 and points.shape == (0, 2)):
                raise ValueError(
                    f"PointPlantCountDataset: bad points shape "
                    f"{points.shape!r} at {path!s}"
                )
        return {
            "input": torch.from_numpy(rgb),
            "points": torch.from_numpy(points),
            "n_points": torch.as_tensor(n_points, dtype=torch.int64),
        }


def collate_points(batch: list[dict]) -> dict:
    """Pad variable-length point arrays to the per-batch max with a sentinel.

    Returns:
      - ``input``    : (B, 3, H, W) float32 stack
      - ``points``   : (B, max_N, 2) float32 — padded with NaN sentinels
      - ``n_points`` : (B,) int64
      - ``mask``     : (B, max_N) bool — True where the slot is a real point
    """
    inputs = torch.stack([b["input"] for b in batch], dim=0)
    n_points = torch.stack([b["n_points"] for b in batch], dim=0)
    max_n = int(n_points.max().item()) if n_points.numel() > 0 else 0
    b = len(batch)
    if max_n == 0:
        points = torch.zeros((b, 1, 2), dtype=torch.float32)
        mask = torch.zeros((b, 1), dtype=torch.bool)
    else:
        points = torch.full((b, max_n, 2), float("nan"), dtype=torch.float32)
        mask = torch.zeros((b, max_n), dtype=torch.bool)
        for i, item in enumerate(batch):
            n = int(item["n_points"].item())
            if n > 0:
                points[i, :n, :] = item["points"]
                mask[i, :n] = True
    return {
        "input": inputs,
        "points": points,
        "n_points": n_points,
        "mask": mask,
    }


# --------------------------------------------------------------------------- #
# Hungarian-matching loss                                                      #
# --------------------------------------------------------------------------- #


def hungarian_loss(
    pred_xy: torch.Tensor,        # (B, N_q, 2)
    pred_scores: torch.Tensor,    # (B, N_q) in [0, 1]
    score_logits: torch.Tensor,   # (B, N_q) raw logits (for BCE-with-logits)
    gt_points: torch.Tensor,      # (B, max_N, 2) padded with NaN
    gt_mask: torch.Tensor,        # (B, max_N) bool
    n_points: torch.Tensor,       # (B,) int64
    lambda_xy: float = LAMBDA_XY_LOSS,
    lambda_score: float = LAMBDA_SCORE_LOSS,
    lambda_no_object: float = LAMBDA_NO_OBJECT,
    lambda_xy_cost: float = LAMBDA_XY_COST,
    lambda_score_cost: float = LAMBDA_SCORE_COST,
) -> tuple[torch.Tensor, dict]:
    """DETR-style Hungarian-matching loss.

    Builds a per-batch-element cost matrix between predicted queries and
    ground-truth points, runs ``scipy.optimize.linear_sum_assignment``,
    then assembles:

      - matched pairs: L1 loss on xy + BCE(score, 1)
      - unmatched predictions: BCE(score, 0) downweighted by
        ``lambda_no_object``

    Returns ``(total_loss, components)`` where components is a dict of
    detached scalar tensors for logging.
    """
    device = pred_xy.device
    b, n_q, _ = pred_xy.shape
    total_xy_loss = pred_xy.sum() * 0.0
    total_score_loss_pos = pred_xy.sum() * 0.0
    total_score_loss_neg = pred_xy.sum() * 0.0
    n_matched_total = 0
    n_unmatched_total = 0

    # Build per-batch-element cost matrices and run Hungarian.
    for i in range(b):
        n_gt = int(n_points[i].item())
        if n_gt == 0:
            # No ground-truth points — all queries are "no plant".
            tgt = torch.zeros((n_q,), dtype=score_logits.dtype, device=device)
            neg_bce = F.binary_cross_entropy_with_logits(
                score_logits[i], tgt, reduction="sum"
            )
            total_score_loss_neg = total_score_loss_neg + neg_bce
            n_unmatched_total += n_q
            continue

        # Cost matrix shape: (n_q, n_gt). All operations on detached tensors
        # because scipy can't autograd through the assignment.
        pxy = pred_xy[i].detach()                  # (n_q, 2)
        ps = pred_scores[i].detach()               # (n_q,)
        gxy = gt_points[i, :n_gt].to(device)       # (n_gt, 2)
        # Pairwise L2 distance.
        diff = pxy.unsqueeze(1) - gxy.unsqueeze(0)  # (n_q, n_gt, 2)
        dist = diff.norm(dim=-1)                    # (n_q, n_gt)
        # Score term: reward queries with high confidence in being matched.
        # (1 - p_match) is "cost of not believing it".
        score_cost = (1.0 - ps).unsqueeze(1).expand(-1, n_gt)
        cost = lambda_xy_cost * dist + lambda_score_cost * score_cost
        cost_np = cost.cpu().numpy()

        row_ind, col_ind = linear_sum_assignment(cost_np)
        # Differentiable losses on matched pairs.
        matched_pxy = pred_xy[i, row_ind]                   # (k, 2)
        matched_gxy = gt_points[i, col_ind].to(device)      # (k, 2)
        xy_l1 = (matched_pxy - matched_gxy).abs().sum()
        total_xy_loss = total_xy_loss + xy_l1
        n_matched_total += len(row_ind)

        # Score loss on the matched pairs — BCE-with-logits, target=1.
        pos_target = torch.ones(
            (len(row_ind),), dtype=score_logits.dtype, device=device
        )
        pos_bce = F.binary_cross_entropy_with_logits(
            score_logits[i, row_ind], pos_target, reduction="sum"
        )
        total_score_loss_pos = total_score_loss_pos + pos_bce

        # Unmatched queries -> target=0.
        unmatched_mask = torch.ones(n_q, dtype=torch.bool, device=device)
        unmatched_mask[torch.as_tensor(row_ind, device=device)] = False
        neg_logits = score_logits[i, unmatched_mask]
        neg_target = torch.zeros_like(neg_logits)
        neg_bce = F.binary_cross_entropy_with_logits(
            neg_logits, neg_target, reduction="sum"
        )
        total_score_loss_neg = total_score_loss_neg + neg_bce
        n_unmatched_total += int(unmatched_mask.sum().item())

    # Normalise by counts.
    n_matched_total = max(n_matched_total, 1)
    n_unmatched_total = max(n_unmatched_total, 1)
    xy_mean = total_xy_loss / n_matched_total
    score_pos_mean = total_score_loss_pos / n_matched_total
    score_neg_mean = total_score_loss_neg / n_unmatched_total

    total_loss = (
        lambda_xy * xy_mean
        + lambda_score * score_pos_mean
        + lambda_no_object * score_neg_mean
    )
    components = {
        "xy_l1": xy_mean.detach(),
        "score_pos": score_pos_mean.detach(),
        "score_neg": score_neg_mean.detach(),
        "n_matched": torch.tensor(float(n_matched_total)),
        "n_unmatched": torch.tensor(float(n_unmatched_total)),
    }
    return total_loss, components


# --------------------------------------------------------------------------- #
# Evaluation                                                                   #
# --------------------------------------------------------------------------- #


def _evaluate(
    model: PointPlantCounter,
    loader: DataLoader,
    device: torch.device,
    score_threshold: float = SCORE_THRESHOLD,
) -> dict:
    """Compute integrated_count_mae on the val split."""
    model.eval()
    abs_errors: list[float] = []
    sq_errors: list[float] = []
    pred_counts: list[int] = []
    gt_counts: list[int] = []
    with torch.no_grad():
        for batch in loader:
            inputs = batch["input"].to(device)
            n_points = batch["n_points"]
            out = model(inputs)
            scores = out["scores"]
            kept = (scores >= score_threshold).sum(dim=1).cpu().numpy()
            gt = n_points.cpu().numpy()
            for p, g in zip(kept, gt):
                pred_counts.append(int(p))
                gt_counts.append(int(g))
                err = abs(int(p) - int(g))
                abs_errors.append(float(err))
                sq_errors.append(float(err ** 2))
    return {
        "integrated_count_mae": float(np.mean(abs_errors)) if abs_errors else 0.0,
        "integrated_count_rmse": float(np.sqrt(np.mean(sq_errors))) if sq_errors else 0.0,
        "n_val_tiles": len(abs_errors),
        "gt_count_mean": float(np.mean(gt_counts)) if gt_counts else 0.0,
        "pred_count_mean": float(np.mean(pred_counts)) if pred_counts else 0.0,
    }


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("train_agriculture_plant_counter_points_gwhd")

    if not DATA_ROOT.is_dir():
        logger.error(
            "Dataset not found at %s. Run "
            "scripts/adapt_gwhd_to_npz_points.py first.",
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
            "Empty split(s): train=%d val=%d", len(train_ds), len(val_ds)
        )
        return 1
    logger.info(
        "datasets ready: train=%d tiles, val=%d tiles",
        len(train_ds), len(val_ds),
    )

    train_loader = DataLoader(
        train_ds,
        batch_size=batch_size,
        shuffle=True,
        num_workers=0,
        collate_fn=collate_points,
    )
    val_loader = DataLoader(
        val_ds,
        batch_size=batch_size,
        shuffle=False,
        num_workers=0,
        collate_fn=collate_points,
    )

    model = PointPlantCounter(
        in_channels=3,
        base_channels=32,
        n_query=N_QUERY,
        d_query=D_QUERY,
        n_heads=N_HEADS,
    ).to(device)
    optimiser = torch.optim.AdamW(
        model.parameters(), lr=lr, weight_decay=weight_decay
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimiser, T_max=epochs
    )

    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    epoch_records: list[dict] = []
    best_count_mae = float("inf")
    best_ckpt_path: Path | None = None
    t0 = time.perf_counter()

    for epoch in range(epochs):
        ep_start = time.perf_counter()
        model.train()
        running_loss = 0.0
        running_xy = 0.0
        running_pos = 0.0
        running_neg = 0.0
        n_batches = 0
        for batch in train_loader:
            inputs = batch["input"].to(device)
            gt_points = batch["points"].to(device)
            gt_mask = batch["mask"].to(device)
            n_points = batch["n_points"].to(device)
            optimiser.zero_grad(set_to_none=True)
            out = model(inputs)
            loss, components = hungarian_loss(
                out["xy"], out["scores"], out["score_logits"],
                gt_points, gt_mask, n_points,
            )
            loss.backward()
            optimiser.step()
            running_loss += float(loss.detach().cpu())
            running_xy += float(components["xy_l1"].cpu())
            running_pos += float(components["score_pos"].cpu())
            running_neg += float(components["score_neg"].cpu())
            n_batches += 1

        scheduler.step()
        train_loss = running_loss / max(n_batches, 1)
        train_xy = running_xy / max(n_batches, 1)
        train_pos = running_pos / max(n_batches, 1)
        train_neg = running_neg / max(n_batches, 1)

        val_metrics = _evaluate(model, val_loader, device)
        lr_now = optimiser.param_groups[0]["lr"]
        ep_secs = time.perf_counter() - ep_start

        logger.info(
            "epoch=%d train_loss=%.6f (xy=%.4f pos=%.4f neg=%.4f) "
            "val_count_mae=%.3f gt=%.2f pred=%.2f lr=%.2e secs=%.1f",
            epoch, train_loss, train_xy, train_pos, train_neg,
            val_metrics["integrated_count_mae"],
            val_metrics["gt_count_mean"], val_metrics["pred_count_mean"],
            lr_now, ep_secs,
        )

        record = {
            "epoch": epoch,
            "train_loss": train_loss,
            "train_xy_l1": train_xy,
            "train_score_pos_bce": train_pos,
            "train_score_neg_bce": train_neg,
            "lr": lr_now,
            "epoch_secs": ep_secs,
            **val_metrics,
        }
        epoch_records.append(record)

        ckpt_path = CKPT_DIR / f"plant_counter_points_epoch_{epoch:04d}.pt"
        torch.save(
            {
                "epoch": epoch,
                "model_state_dict": model.state_dict(),
                "model_config": {
                    "in_channels": 3,
                    "base_channels": 32,
                    "n_query": N_QUERY,
                    "d_query": D_QUERY,
                    "n_heads": N_HEADS,
                },
            },
            ckpt_path,
        )
        if val_metrics["integrated_count_mae"] < best_count_mae:
            best_count_mae = val_metrics["integrated_count_mae"]
            best_ckpt_path = ckpt_path

    wall_secs = time.perf_counter() - t0
    if best_ckpt_path is None:
        logger.error("no checkpoint produced")
        return 1

    # Promote the best checkpoint to the candidate filename ONLY if it
    # beats the density-map baseline. Otherwise leave it as a diagnostic
    # ``plant_counter_points_epoch_*.pt`` file.
    beat_baseline = best_count_mae < DENSITY_BASELINE_COUNT_MAE
    candidate_path: Path | None = None
    if beat_baseline:
        candidate_path = CKPT_DIR / CANDIDATE_NAME
        candidate_path.write_bytes(best_ckpt_path.read_bytes())
        logger.info(
            "candidate promoted: best_count_mae=%.3f beats baseline=%.3f",
            best_count_mae, DENSITY_BASELINE_COUNT_MAE,
        )
    else:
        logger.warning(
            "best_count_mae=%.3f did NOT beat density-map baseline=%.3f — "
            "registry stays at -scaffold; checkpoint preserved for "
            "diagnostic value at %s",
            best_count_mae, DENSITY_BASELINE_COUNT_MAE, best_ckpt_path,
        )

    run_record = {
        "candidate_checkpoint": (
            str(candidate_path) if candidate_path is not None
            else "(not promoted — see best_diagnostic_checkpoint)"
        ),
        "best_diagnostic_checkpoint": str(best_ckpt_path),
        "beat_density_map_baseline": beat_baseline,
        "density_baseline_count_mae": DENSITY_BASELINE_COUNT_MAE,
        "best_epoch": int(
            np.argmin([r["integrated_count_mae"] for r in epoch_records])
        ),
        "best_integrated_count_mae": best_count_mae,
        "wall_clock_secs": wall_secs,
        "epochs": epoch_records,
        "data_root": str(DATA_ROOT),
        "device": "cpu",
        "batch_size": batch_size,
        "lr": lr,
        "weight_decay": weight_decay,
        "model": (
            f"PointPlantCounter(in_channels=3, base_channels=32, "
            f"n_query={N_QUERY}, d_query={D_QUERY}, n_heads={N_HEADS})"
        ),
        "loss": (
            "Hungarian matching: cost = "
            f"{LAMBDA_XY_COST}*||pred_xy - gt_xy||_2 + "
            f"{LAMBDA_SCORE_COST}*(1 - pred_score); matched pairs contribute "
            f"{LAMBDA_XY_LOSS}*L1(xy) + {LAMBDA_SCORE_LOSS}*BCE(score, 1); "
            f"unmatched contribute {LAMBDA_NO_OBJECT}*BCE(score, 0)."
        ),
        "score_threshold_for_count": SCORE_THRESHOLD,
        "training_data_kind": (
            "plant_counter_points_v1 (GWHD 2021 adapted via "
            "scripts/adapt_gwhd_to_npz_points.py per ADR-0006; same train/val "
            "partition as the density-map sibling)"
        ),
        "stage": "candidate" if beat_baseline else "scaffold",
        "production_ready": False,
        "production_note": (
            "Architectural-hypothesis sibling of PlantCounter. Whether this "
            "head replaces the density-map canonical depends on this run's "
            "best_integrated_count_mae beating the 1.130 density-map "
            "baseline. WHEAT-ONLY (GWHD coverage); held-out split is "
            "session-level not customer-site-level. -shadow requires "
            "held-out-customer-site evaluation per the cv-ml hard rule."
        ),
        "source": {
            "name": "Global Wheat Head Detection (GWHD) 2021",
            "license": LICENSE_TEXT,
            "citation": CITATION,
            "canonical_url": "http://www.global-wheat.com/",
            "fetch_url": (
                "https://zenodo.org/api/records/5092309/files/"
                "gwhd_2021.zip/content"
            ),
        },
        "attribution_verbatim_cc_by_4_0": ATTRIBUTION_VERBATIM,
        "adr": "docs/adr/ADR-0006-gwhd-adoption.md",
    }
    (CKPT_DIR / "training_run_points.json").write_text(
        json.dumps(run_record, indent=2), encoding="utf-8"
    )
    logger.info("best_count_mae=%.3f wall_clock=%.1fs", best_count_mae, wall_secs)
    logger.info(
        "run summary: %s", CKPT_DIR / "training_run_points.json"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
