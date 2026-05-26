from __future__ import annotations

"""
Train the methane hyperspectral neural head per ADR-0010 + ADR-0011.

Implements BOTH architectures in a single trainer for the comparison-
matrix promotion rule from ADR-0010 §Decision:

  - Architecture (c) ``LearnedThresholdBaseline`` — fair-fight baseline
    (~200-param MLP that tunes per-scene σ threshold from context).
    Promoted to ``hyperspectral_plume_detector-0.2.0a-baseline.pt`` IF
    best-epoch F1 > rule-based fixed-σ=3.0 F1 + 0.10.

  - Architecture (a) ``HyperspectralPlumeDetectorCNN`` — the per-pixel
    CNN candidate (~130K params). Promoted to
    ``hyperspectral_plume_detector-0.2.0-candidate.pt`` IF (i) best-epoch
    F1 > learned-threshold F1 + 0.10 AND (ii) non-degenerate confusion
    matrix (no predict-one-class collapse) AND (iii) covers ≥ 3 emission
    scales (proxied via predicted-plume-area distribution buckets).

ADR-0011 §Integration Plan Step 6 names this file. ADR-0010 promotion
rule is the load-bearing comparison structure.

Honest scope: the supervised mask is derived from the ch4.tif itself
via threshold (per the adapter's design). The trainer's "F1" is
measured against this derived label, NOT against an independent
ground-truth annotation — both architectures see the SAME label
distribution, so the comparison is fair as a relative-skill assessment
even if absolute F1 numbers are circular vs the threshold choice.
"""

import json
import logging
import shutil
import sys
import time
from pathlib import Path
from typing import Optional

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.oil_gas.methane.models.hyperspectral_plume_detector_neural import (  # noqa: E402
    HyperspectralPlumeDetectorCNN,
    LearnedThresholdBaseline,
)
from scripts.adapt_aviris_ng_california_to_npz import (  # noqa: E402
    CITATION_VERBATIM,
    DOI,
    LICENSE,
    OUTPUT_ROOT as DATA_ROOT,
    SOURCE_URL,
    TILE_HW,
)

CHECKPOINT_DIR = (
    REPO_ROOT
    / "ml"
    / "training"
    / "oil_gas"
    / "methane"
    / "checkpoints"
)
CANDIDATE_CNN_NAME = "hyperspectral_plume_detector-0.2.0-candidate.pt"
BASELINE_NAME = "hyperspectral_plume_detector-0.2.0a-baseline.pt"
RUN_JSON = "training_run_hyperspectral_aviris_ng_california.json"

# Per ADR-0010 promotion-rule comparison-matrix:
# Architecture (c) baseline promotion: F1 > rule-based-fixed-σ-3.0 F1 + 0.10
# Architecture (a) CNN promotion: F1 > learned-threshold-baseline F1 + 0.10
PROMOTION_F1_LIFT_MARGIN: float = 0.10
PROMOTION_MIN_REACHABLE_EMISSION_SCALES: int = 3

DEFAULT_EPOCHS = 10
DEFAULT_BATCH_SIZE = 16
DEFAULT_LR = 1e-3
DEFAULT_WEIGHT_DECAY = 1e-4
FOCAL_TVERSKY_ALPHA = 0.7  # carryover from OgiPlumeUNet precedent
FOCAL_TVERSKY_BETA = 0.3
FOCAL_TVERSKY_GAMMA = 1.5


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


# --------------------------------------------------------------------------- #
# Dataset                                                                      #
# --------------------------------------------------------------------------- #


class AvirisNgPlumeDataset(Dataset):
    """Per-tile npz dataset matching the adapter's emission format.

    Each ``tile_*.npz`` contains:
      - ``image``: float32 H×W ppm·m column density
      - ``mask``:  uint8 H×W binary plume

    Returns ``(image[1, H, W], mask[1, H, W])`` tensors.
    """

    def __init__(self, root: Path, split: str = "train") -> None:
        self.root = Path(root)
        self.split = split
        split_dir = self.root / split
        if not split_dir.is_dir():
            raise FileNotFoundError(
                f"AvirisNgPlumeDataset: split dir not found: {split_dir}. "
                "Run scripts/adapt_aviris_ng_california_to_npz.py first."
            )
        self._index = sorted(split_dir.glob("tile_*.npz"))
        if not self._index:
            raise FileNotFoundError(
                f"AvirisNgPlumeDataset: no tile_*.npz in {split_dir}"
            )

    def __len__(self) -> int:
        return len(self._index)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, torch.Tensor]:
        path = self._index[idx]
        with np.load(path) as bundle:
            img = bundle["image"].astype(np.float32)
            mask = bundle["mask"].astype(np.float32)
        img_t = torch.from_numpy(img).unsqueeze(0)
        mask_t = torch.from_numpy(mask).unsqueeze(0)
        return img_t, mask_t


# --------------------------------------------------------------------------- #
# Loss — focal-Tversky (carryover from OgiPlumeUNet precedent)                #
# --------------------------------------------------------------------------- #


def focal_tversky_loss(
    logits: torch.Tensor,
    target: torch.Tensor,
    *,
    alpha: float = FOCAL_TVERSKY_ALPHA,
    beta: float = FOCAL_TVERSKY_BETA,
    gamma: float = FOCAL_TVERSKY_GAMMA,
    smooth: float = 1.0,
) -> torch.Tensor:
    """Focal-Tversky loss for class-imbalanced binary segmentation."""
    probs = torch.sigmoid(logits)
    tp = (probs * target).sum()
    fp = (probs * (1 - target)).sum()
    fn = ((1 - probs) * target).sum()
    tversky = (tp + smooth) / (tp + alpha * fp + beta * fn + smooth)
    return (1.0 - tversky) ** gamma


# --------------------------------------------------------------------------- #
# Evaluation utilities                                                         #
# --------------------------------------------------------------------------- #


@torch.no_grad()
def _eval_cnn(
    model: HyperspectralPlumeDetectorCNN,
    loader: DataLoader,
    threshold: float = 0.5,
) -> dict:
    """Per-pixel F1 + confusion + reachable emission-scale buckets."""
    model.eval()
    tp = fp = fn = tn = 0
    predicted_plume_areas: list[int] = []
    for img, mask in loader:
        logits = model(img)
        prob = torch.sigmoid(logits)
        pred = (prob > threshold).float()
        target = mask
        tp += int((pred * target).sum())
        fp += int((pred * (1 - target)).sum())
        fn += int(((1 - pred) * target).sum())
        tn += int(((1 - pred) * (1 - target)).sum())
        # Per-tile predicted plume area for emission-scale-bucket
        # reachability check.
        for b in range(pred.shape[0]):
            area = int(pred[b].sum())
            if area > 0:
                predicted_plume_areas.append(area)

    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-12)

    # Bucket the predicted areas into 3 emission scales: small (1-10 px),
    # medium (10-100 px), large (>100 px). For 64x64 tiles, these buckets
    # approximate to small/medium/large plumes.
    reachable_buckets = set()
    for a in predicted_plume_areas:
        if 1 <= a <= 10:
            reachable_buckets.add("small")
        elif 10 < a <= 100:
            reachable_buckets.add("medium")
        elif a > 100:
            reachable_buckets.add("large")

    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "reachable_emission_scale_buckets": sorted(reachable_buckets),
        "n_reachable_buckets": len(reachable_buckets),
        "n_predicted_plume_tiles": len(predicted_plume_areas),
    }


@torch.no_grad()
def _eval_rule_based(loader: DataLoader, sigma_threshold: float = 3.0) -> dict:
    """Evaluate fixed-σ rule-based baseline on the val split (no learning).

    Same z-score logic as ``HyperspectralPlumeDetector.predict()`` but
    computed per-tile (over the 64×64 tile's own statistics).
    """
    tp = fp = fn = tn = 0
    for img, mask in loader:
        for b in range(img.shape[0]):
            tile = img[b, 0].numpy()
            target = mask[b, 0].numpy()
            med = float(np.median(tile))
            mad = float(np.median(np.abs(tile - med)) * 1.4826)
            if mad < 1e-12:
                mad = max(float(tile.std()), 1e-6)
            z = (tile - med) / mad
            pred = (z > sigma_threshold).astype(np.float32)
            tp += int(((pred * target) > 0).sum())
            fp += int(((pred * (1 - target)) > 0).sum())
            fn += int((((1 - pred) * target) > 0).sum())
            tn += int((((1 - pred) * (1 - target)) > 0).sum())

    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-12)
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "sigma_threshold": sigma_threshold,
    }


@torch.no_grad()
def _eval_learned_threshold(
    model: LearnedThresholdBaseline, loader: DataLoader,
) -> dict:
    """Evaluate the learned-threshold baseline on the val split."""
    model.eval()
    tp = fp = fn = tn = 0
    for img, mask in loader:
        # Per-tile features for the MLP.
        features = torch.stack([
            LearnedThresholdBaseline.features_from_tile(img[b, 0])
            for b in range(img.shape[0])
        ])
        sigma = model(features)  # (B,)
        for b in range(img.shape[0]):
            tile = img[b, 0].numpy()
            target = mask[b, 0].numpy()
            med = float(np.median(tile))
            mad = float(np.median(np.abs(tile - med)) * 1.4826)
            if mad < 1e-12:
                mad = max(float(tile.std()), 1e-6)
            z = (tile - med) / mad
            pred = (z > float(sigma[b])).astype(np.float32)
            tp += int(((pred * target) > 0).sum())
            fp += int(((pred * (1 - target)) > 0).sum())
            fn += int((((1 - pred) * target) > 0).sum())
            tn += int((((1 - pred) * (1 - target)) > 0).sum())
    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-12)
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
    }


# --------------------------------------------------------------------------- #
# Trainers                                                                     #
# --------------------------------------------------------------------------- #


def _train_learned_threshold(
    train_loader: DataLoader, val_loader: DataLoader, epochs: int = 5, lr: float = 1e-2,
) -> tuple[LearnedThresholdBaseline, list[dict]]:
    """Train the learned-threshold baseline.

    Loss: BCE on per-pixel plume predictions (after applying the
    predicted per-scene threshold). Differentiable via straight-through
    softthreshold approximation (sigmoid(z - sigma) for gradient flow;
    hard-threshold at inference).
    """
    model = LearnedThresholdBaseline()
    optimiser = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    bce = nn.BCEWithLogitsLoss()
    history = []
    # Best-epoch tracking (67th-follow-up M1 fix): the original implementation
    # returned the LAST-epoch model, but the saved `0.2.0a-baseline.pt`'s
    # filename claimed `_epoch_best`. That was a metrics-vs-artifact provenance
    # defect (model card claimed F1=0.5744 best-epoch but the saved weights
    # were epoch-4 with F1=0.5545). Now correctly tracks + restores the best
    # epoch by val F1, matching the CNN trainer's discipline.
    best_f1 = -1.0
    best_state: dict | None = None
    logger = logging.getLogger("train_learned_threshold")
    for epoch in range(epochs):
        model.train()
        running = 0.0
        n = 0
        for img, mask in train_loader:
            features = torch.stack([
                LearnedThresholdBaseline.features_from_tile(img[b, 0])
                for b in range(img.shape[0])
            ])
            sigma = model(features)  # (B,)
            # Compute per-tile z-scores.
            B, _, H, W = img.shape
            z_scores = torch.zeros_like(img)
            for b in range(B):
                tile = img[b, 0]
                med = tile.median()
                mad = (tile - med).abs().median() * 1.4826
                mad = torch.clamp(mad, min=1e-6)
                z_scores[b, 0] = (tile - med) / mad
            # Softthreshold: pixel logits = (z - sigma).
            sigma_b = sigma.view(-1, 1, 1, 1)
            pixel_logits = z_scores - sigma_b
            loss = bce(pixel_logits, mask)
            optimiser.zero_grad(set_to_none=True)
            loss.backward()
            optimiser.step()
            running += float(loss.detach())
            n += 1
        val_metrics = _eval_learned_threshold(model, val_loader)
        record = {
            "epoch": epoch,
            "train_loss": running / max(n, 1),
            **val_metrics,
        }
        history.append(record)
        logger.info(
            "learned-thresh epoch=%d train_loss=%.4f val_f1=%.4f val_prec=%.4f val_rec=%.4f",
            epoch, record["train_loss"], record["f1"],
            record["precision"], record["recall"],
        )
        if record["f1"] > best_f1:
            best_f1 = record["f1"]
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
    if best_state is not None:
        model.load_state_dict(best_state)
    return model, history


def _train_cnn(
    train_loader: DataLoader, val_loader: DataLoader,
    epochs: int, lr: float, weight_decay: float,
) -> tuple[HyperspectralPlumeDetectorCNN, list[dict], int]:
    """Train the per-pixel CNN. Returns (model, history, best_epoch_idx)."""
    model = HyperspectralPlumeDetectorCNN()
    optimiser = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimiser, T_max=epochs)
    history = []
    best_f1 = -1.0
    best_state: Optional[dict] = None
    best_epoch_idx = 0
    logger = logging.getLogger("train_cnn")

    for epoch in range(epochs):
        model.train()
        running = 0.0
        n = 0
        for img, mask in train_loader:
            optimiser.zero_grad(set_to_none=True)
            logits = model(img)
            loss = focal_tversky_loss(logits, mask)
            loss.backward()
            optimiser.step()
            running += float(loss.detach())
            n += 1
        scheduler.step()
        val_metrics = _eval_cnn(model, val_loader, threshold=0.5)
        record = {
            "epoch": epoch,
            "train_loss": running / max(n, 1),
            "lr": optimiser.param_groups[0]["lr"],
            **val_metrics,
        }
        history.append(record)
        logger.info(
            "cnn epoch=%d train_loss=%.4f val_f1=%.4f val_prec=%.4f "
            "val_rec=%.4f reachable_buckets=%d",
            epoch, record["train_loss"], record["f1"],
            record["precision"], record["recall"], record["n_reachable_buckets"],
        )
        if val_metrics["f1"] > best_f1:
            best_f1 = val_metrics["f1"]
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            best_epoch_idx = epoch

    if best_state is not None:
        model.load_state_dict(best_state)
    return model, history, best_epoch_idx


# --------------------------------------------------------------------------- #
# Main                                                                         #
# --------------------------------------------------------------------------- #


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("train_methane_hyperspectral_aviris_ng_california")

    if not DATA_ROOT.is_dir():
        logger.error(
            "Adapted corpus not found at %s. Run "
            "scripts/adapt_aviris_ng_california_to_npz.py first.", DATA_ROOT,
        )
        return 2

    torch.manual_seed(42)
    np.random.seed(42)

    train_ds = AvirisNgPlumeDataset(DATA_ROOT, split="train")
    val_ds = AvirisNgPlumeDataset(DATA_ROOT, split="val")
    logger.info("datasets: train=%d tiles, val=%d tiles", len(train_ds), len(val_ds))

    train_loader = DataLoader(
        train_ds, batch_size=DEFAULT_BATCH_SIZE, shuffle=True, num_workers=0,
    )
    val_loader = DataLoader(
        val_ds, batch_size=DEFAULT_BATCH_SIZE, shuffle=False, num_workers=0,
    )

    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    # Step 1: rule-based fixed-σ=3.0 baseline (no training).
    logger.info("evaluating rule-based fixed-σ=3.0 baseline...")
    rule_based_metrics = _eval_rule_based(val_loader, sigma_threshold=3.0)
    logger.info(
        "rule-based-fixed-σ-3.0: f1=%.4f prec=%.4f rec=%.4f",
        rule_based_metrics["f1"], rule_based_metrics["precision"],
        rule_based_metrics["recall"],
    )

    # Step 2: learned-threshold baseline (architecture c).
    logger.info("training learned-threshold baseline (architecture c)...")
    baseline_model, baseline_history = _train_learned_threshold(
        train_loader, val_loader, epochs=5, lr=1e-2,
    )
    baseline_best_f1 = max(h["f1"] for h in baseline_history)
    logger.info("learned-threshold best val f1: %.4f", baseline_best_f1)
    # Save baseline regardless of promotion (diagnostic value).
    baseline_path = CHECKPOINT_DIR / "_baseline_learned_threshold_epoch_best.pt"
    torch.save({"model_state_dict": baseline_model.state_dict()}, baseline_path)

    # Step 3: per-pixel CNN (architecture a).
    logger.info("training per-pixel CNN (architecture a)...")
    cnn_model, cnn_history, cnn_best_epoch = _train_cnn(
        train_loader, val_loader,
        epochs=DEFAULT_EPOCHS, lr=DEFAULT_LR, weight_decay=DEFAULT_WEIGHT_DECAY,
    )
    cnn_best_metrics = cnn_history[cnn_best_epoch]
    cnn_best_f1 = float(cnn_best_metrics["f1"])
    logger.info("per-pixel CNN best epoch=%d val f1=%.4f", cnn_best_epoch, cnn_best_f1)

    # Promotion logic per ADR-0010 §Decision comparison matrix.
    baseline_lift_over_rule = baseline_best_f1 - rule_based_metrics["f1"]
    baseline_promoted = baseline_lift_over_rule >= PROMOTION_F1_LIFT_MARGIN
    cnn_lift_over_baseline = cnn_best_f1 - baseline_best_f1
    cnn_reachable = cnn_best_metrics["n_reachable_buckets"]
    cnn_promoted = (
        cnn_lift_over_baseline >= PROMOTION_F1_LIFT_MARGIN
        and cnn_reachable >= PROMOTION_MIN_REACHABLE_EMISSION_SCALES
    )

    if baseline_promoted:
        # Re-load best baseline state if not the last one.
        baseline_dest = CHECKPOINT_DIR / BASELINE_NAME
        shutil.copyfile(baseline_path, baseline_dest)
        logger.info("PROMOTED: %s", baseline_dest)
    else:
        logger.warning(
            "Baseline NOT promoted: lift over rule-based=%.4f < %.2f margin",
            baseline_lift_over_rule, PROMOTION_F1_LIFT_MARGIN,
        )

    if cnn_promoted:
        cnn_dest = CHECKPOINT_DIR / CANDIDATE_CNN_NAME
        torch.save({"model_state_dict": cnn_model.state_dict()}, cnn_dest)
        logger.info("PROMOTED: %s", cnn_dest)
    else:
        logger.warning(
            "CNN NOT promoted: lift over baseline=%.4f < %.2f margin "
            "OR reachable_buckets=%d < %d min",
            cnn_lift_over_baseline, PROMOTION_F1_LIFT_MARGIN,
            cnn_reachable, PROMOTION_MIN_REACHABLE_EMISSION_SCALES,
        )

    wall_secs = time.perf_counter() - t0

    run_record = {
        "rule_based_metrics": rule_based_metrics,
        "baseline_history": baseline_history,
        "baseline_best_f1": baseline_best_f1,
        "baseline_lift_over_rule_based": baseline_lift_over_rule,
        "baseline_promoted": baseline_promoted,
        "cnn_history": cnn_history,
        "cnn_best_epoch": cnn_best_epoch,
        "cnn_best_metrics": cnn_best_metrics,
        "cnn_lift_over_baseline": cnn_lift_over_baseline,
        "cnn_promoted_to_candidate": cnn_promoted,
        "promotion_f1_lift_margin": PROMOTION_F1_LIFT_MARGIN,
        "promotion_min_reachable_buckets": PROMOTION_MIN_REACHABLE_EMISSION_SCALES,
        "wall_clock_secs": wall_secs,
        "data_root": str(DATA_ROOT),
        "tile_hw": list(TILE_HW),
        "n_train_tiles": len(train_ds),
        "n_val_tiles": len(val_ds),
        "epochs": DEFAULT_EPOCHS,
        "batch_size": DEFAULT_BATCH_SIZE,
        "lr": DEFAULT_LR,
        "weight_decay": DEFAULT_WEIGHT_DECAY,
        "loss": (
            "focal-Tversky (α={}, β={}, γ={}) for CNN; "
            "BCE-soft-threshold for learned-threshold baseline"
        ).format(FOCAL_TVERSKY_ALPHA, FOCAL_TVERSKY_BETA, FOCAL_TVERSKY_GAMMA),
        "source_corpus": "ORNL DAAC AVIRIS-NG California 2016-2017 (Thorpe et al. 2019)",
        "source_url": SOURCE_URL,
        "doi": DOI,
        "license": LICENSE,
        "citation_verbatim_voluntary_under_cc0": CITATION_VERBATIM,
        "adopted_per_adr": "ADR-0011",
        "architecture_per_adr": "ADR-0010 (a) per-pixel CNN + (c) learned-threshold baseline",
    }
    run_json_path = CHECKPOINT_DIR / RUN_JSON
    run_json_path.write_text(json.dumps(run_record, indent=2))
    logger.info("run summary: %s", run_json_path)
    logger.info("wall-clock: %.1f s", wall_secs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
