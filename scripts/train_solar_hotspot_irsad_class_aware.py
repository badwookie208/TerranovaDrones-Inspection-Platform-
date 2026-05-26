from __future__ import annotations

"""
Train ``HotspotUNet(enable_aux_head=True)`` on the class-aware IRSAD
corpus per ADR-0012 §Decision cv-ml Option 1c + the 63rd/64th audit-
doc follow-ups.

Architecture (per the `enable_aux_head=True` flag added to HotspotUNet):
- Existing 4-stage U-Net trunk + mask_head + conf_head (unchanged).
- NEW aux_head: nn.Conv2d(c1, 1, 1) producing aux_logits, supervised
  against the per-tile mask_het channel.

Loss:
  L = focal_tversky(mask_logits, mask_pos) + AUX_LOSS_WEIGHT * focal_tversky(aux_logits, mask_het)

The auxiliary loss teaches the model to ROUTE its predictions: for
negative-class chips the aux_head fires (heterogeneity, not defect);
for positive-class chips the mask_head fires (real defect).

Promotion rule
==============
Write `hotspot_unet-0.3.0-candidate.pt` IF:
  - best-epoch val mask_logits F1 on POSITIVE-class chips is >= the
    existing 0.2.0-candidate's IRSAD-cross-sample-val F1 (0.7341)
  - AND best-epoch FALSE-positive rate on NEGATIVE-class chips is
    MATERIALLY LOWER than the existing 0.2.0-candidate's 4.07%
    (target: ≤ 2.0% — a 50%+ reduction)

If both criteria pass, promote. Otherwise keep diagnostic checkpoints
only and document as an honest negative finding.
"""

import json
import logging
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.solar.thermal.models.hotspot_unet import HotspotUNet  # noqa: E402
from ml.training.solar.thermal.hotspot_train import (  # noqa: E402
    focal_tversky_loss,
)
from scripts.adapt_irsad_to_npz import POSITIVE_CLASSES  # noqa: E402  source-of-truth for chip-class routing

DATA_ROOT = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "data" / "irsad_class_aware_v1"
CKPT_DIR = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"
CANDIDATE_NAME = "hotspot_unet-0.3.0-candidate.pt"
RUN_JSON = "training_run_irsad_class_aware.json"

# Promotion thresholds.
BASELINE_F1_POS_CLASS = 0.7341  # from 59th follow-up (eval_irsad_held_out.json)
BASELINE_NEG_FP_RATE = 0.0407   # from 59th follow-up
PROMOTION_F1_FLOOR = BASELINE_F1_POS_CLASS  # must equal or exceed
PROMOTION_NEG_FP_CEILING = 0.02  # target: at least 50% reduction from baseline

AUX_LOSS_WEIGHT: float = 0.5
DECISION_THRESHOLD: float = 0.5

DEFAULT_EPOCHS = 10
DEFAULT_BATCH_SIZE = 16
DEFAULT_LR = 1e-3
DEFAULT_WEIGHT_DECAY = 1e-4


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


class ClassAwareIRSADDataset(Dataset):
    """Reads tile_*.npz with (image, mask_pos, mask_het, cls)."""

    def __init__(self, root: Path, split: str) -> None:
        self.root = Path(root)
        self.split = split
        split_dir = self.root / split
        if not split_dir.is_dir():
            raise FileNotFoundError(f"split dir missing: {split_dir}")
        self._index = sorted(split_dir.glob("tile_*.npz"))
        if not self._index:
            raise FileNotFoundError(f"no tile_*.npz in {split_dir}")

    def __len__(self) -> int:
        return len(self._index)

    def __getitem__(self, idx: int):
        path = self._index[idx]
        with np.load(path) as bundle:
            image = bundle["image"].astype(np.float32)
            mask_pos = bundle["mask_pos"].astype(np.float32)
            mask_het = bundle["mask_het"].astype(np.float32)
            cls = str(bundle["cls"])
        image = image - float(image.mean())
        image_t = torch.from_numpy(image).unsqueeze(0)
        mask_pos_t = torch.from_numpy(mask_pos).unsqueeze(0)
        mask_het_t = torch.from_numpy(mask_het).unsqueeze(0)
        return image_t, mask_pos_t, mask_het_t, cls


@torch.no_grad()
def _evaluate(
    model: HotspotUNet, loader: DataLoader, decision_threshold: float = DECISION_THRESHOLD,
) -> dict:
    model.eval()
    # Pixel-level micro metrics, partitioned by chip class (positive vs negative).
    pos_tp = pos_fp = pos_fn = pos_tn = 0
    neg_pos_pred_pixels = 0
    neg_total_pixels = 0
    for image, mask_pos, mask_het, cls in loader:
        out = model(image)
        prob_main = torch.sigmoid(out["mask_logits"])
        pred_main = (prob_main > decision_threshold).float()
        cls_list = list(cls) if hasattr(cls, "__iter__") and not isinstance(cls, str) else [cls]
        for b in range(image.shape[0]):
            cls_b = cls_list[b]
            target_main = mask_pos[b, 0].numpy()
            pred_b = pred_main[b, 0].numpy()
            if cls_b in POSITIVE_CLASSES:
                # Positive-class chip — accumulate F1 over mask_pos target
                pos_tp += int(((pred_b == 1) & (target_main == 1)).sum())
                pos_fp += int(((pred_b == 1) & (target_main == 0)).sum())
                pos_fn += int(((pred_b == 0) & (target_main == 1)).sum())
                pos_tn += int(((pred_b == 0) & (target_main == 0)).sum())
            else:
                # Negative-class chip — accumulate false-positive rate
                neg_pos_pred_pixels += int(pred_b.sum())
                neg_total_pixels += int(pred_b.size)
    pos_precision = pos_tp / max(pos_tp + pos_fp, 1)
    pos_recall = pos_tp / max(pos_tp + pos_fn, 1)
    pos_f1 = 2 * pos_precision * pos_recall / max(pos_precision + pos_recall, 1e-12)
    neg_fp_rate = neg_pos_pred_pixels / max(neg_total_pixels, 1)
    return {
        "pos_class_f1": float(pos_f1),
        "pos_class_precision": float(pos_precision),
        "pos_class_recall": float(pos_recall),
        "pos_class_tp": pos_tp,
        "pos_class_fp": pos_fp,
        "pos_class_fn": pos_fn,
        "neg_class_fp_rate": float(neg_fp_rate),
        "neg_class_pred_positive_pixels": neg_pos_pred_pixels,
        "neg_class_total_pixels": neg_total_pixels,
    }


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("train_solar_hotspot_irsad_class_aware")

    if not DATA_ROOT.is_dir():
        logger.error("adapted dataset missing: %s", DATA_ROOT)
        return 2

    torch.manual_seed(42)
    np.random.seed(42)

    train_ds = ClassAwareIRSADDataset(DATA_ROOT, split="train")
    val_ds = ClassAwareIRSADDataset(DATA_ROOT, split="val")
    logger.info("train=%d val=%d tiles", len(train_ds), len(val_ds))

    train_loader = DataLoader(train_ds, batch_size=DEFAULT_BATCH_SIZE, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=DEFAULT_BATCH_SIZE, shuffle=False, num_workers=0)

    model = HotspotUNet(in_channels=1, base_channels=32, enable_aux_head=True)
    optimiser = torch.optim.AdamW(model.parameters(), lr=DEFAULT_LR, weight_decay=DEFAULT_WEIGHT_DECAY)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimiser, T_max=DEFAULT_EPOCHS)

    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    history = []
    # Gate-aware selection per 65th-follow-up M4 fix: prefer the highest-F1
    # epoch that PASSES BOTH promotion thresholds. Only if no epoch passes
    # both do we fall back to the linear-score best for diagnostic value.
    best_gate_f1 = -1.0
    best_gate_state = None
    best_gate_epoch = -1
    best_score = -1.0
    best_score_state = None
    best_score_epoch = 0
    t0 = time.perf_counter()

    for epoch in range(DEFAULT_EPOCHS):
        model.train()
        running_loss = running_main = running_aux = 0.0
        n_batches = 0
        for image, mask_pos, mask_het, _cls in train_loader:
            optimiser.zero_grad(set_to_none=True)
            out = model(image)
            l_main = focal_tversky_loss(out["mask_logits"], mask_pos)
            l_aux = focal_tversky_loss(out["aux_logits"], mask_het)
            loss = l_main + AUX_LOSS_WEIGHT * l_aux
            loss.backward()
            optimiser.step()
            running_loss += float(loss.detach())
            running_main += float(l_main.detach())
            running_aux += float(l_aux.detach())
            n_batches += 1
        scheduler.step()
        train_loss = running_loss / max(n_batches, 1)
        val_metrics = _evaluate(model, val_loader)
        record = {
            "epoch": epoch,
            "train_loss": train_loss,
            "train_main_loss": running_main / max(n_batches, 1),
            "train_aux_loss": running_aux / max(n_batches, 1),
            "lr": optimiser.param_groups[0]["lr"],
            **val_metrics,
        }
        history.append(record)
        score = val_metrics["pos_class_f1"] - 2 * val_metrics["neg_class_fp_rate"]
        logger.info(
            "epoch=%d loss=%.4f (main=%.4f aux=%.4f) | pos_f1=%.4f neg_fp_rate=%.4f score=%.4f",
            epoch, train_loss, record["train_main_loss"], record["train_aux_loss"],
            val_metrics["pos_class_f1"], val_metrics["neg_class_fp_rate"], score,
        )
        # Track BOTH gate-passers and linear-score best so the promotion
        # rule and diagnostic-fallback are consistent (M4 fix).
        passes_gate = (
            val_metrics["pos_class_f1"] >= PROMOTION_F1_FLOOR
            and val_metrics["neg_class_fp_rate"] <= PROMOTION_NEG_FP_CEILING
        )
        if passes_gate and val_metrics["pos_class_f1"] > best_gate_f1:
            best_gate_f1 = val_metrics["pos_class_f1"]
            best_gate_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            best_gate_epoch = epoch
        if score > best_score:
            best_score = score
            best_score_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            best_score_epoch = epoch

    wall_secs = time.perf_counter() - t0

    # Promote if any epoch passed both gates; otherwise diagnostic from
    # the linear-score best (gate-aware selection per 65th-follow-up M4).
    promote = best_gate_state is not None
    if promote:
        model.load_state_dict(best_gate_state)
        best_epoch = best_gate_epoch
    elif best_score_state is not None:
        model.load_state_dict(best_score_state)
        best_epoch = best_score_epoch
    best_metrics = history[best_epoch]

    if promote:
        out_path = CKPT_DIR / CANDIDATE_NAME
        torch.save({"model_state_dict": model.state_dict()}, out_path)
        logger.info(
            "PROMOTED → %s (pos_f1=%.4f >= %.4f floor; neg_fp=%.4f <= %.4f ceiling)",
            out_path, best_metrics["pos_class_f1"], PROMOTION_F1_FLOOR,
            best_metrics["neg_class_fp_rate"], PROMOTION_NEG_FP_CEILING,
        )
    else:
        out_path = CKPT_DIR / "hotspot_unet-0.3.0a-diagnostic.pt"
        torch.save({"model_state_dict": model.state_dict()}, out_path)
        logger.warning(
            "NOT PROMOTED — diagnostic at %s (pos_f1=%.4f vs %.4f floor; neg_fp=%.4f vs %.4f ceiling)",
            out_path, best_metrics["pos_class_f1"], PROMOTION_F1_FLOOR,
            best_metrics["neg_class_fp_rate"], PROMOTION_NEG_FP_CEILING,
        )

    run_record = {
        "training_corpus": (
            "IRSAD class-aware v1 (4003 train + 998 val; "
            "same seed=42 + same complement-of-training-subset as irsad_v1 "
            "for held-out eval; train/val split differs by ~1 chip per class "
            "from irsad_v1 because the class-aware adapter's "
            "N_TRAIN_TARGET=4002, N_VAL_TARGET=999 vs irsad_v1's 4000+1000. "
            "See 65th audit-doc follow-up M1."
        ),
        "architecture": "HotspotUNet(enable_aux_head=True) per ADR-0012 cv-ml Option 1c",
        "loss": f"focal_tversky(mask_logits, mask_pos) + {AUX_LOSS_WEIGHT} * focal_tversky(aux_logits, mask_het)",
        "decision_threshold": DECISION_THRESHOLD,
        "baseline_f1_pos_class_from_59th_follow_up": BASELINE_F1_POS_CLASS,
        "baseline_neg_class_fp_rate_from_59th_follow_up": BASELINE_NEG_FP_RATE,
        "promotion_f1_floor": PROMOTION_F1_FLOOR,
        "promotion_neg_fp_ceiling": PROMOTION_NEG_FP_CEILING,
        "promoted": promote,
        "selection_method": "gate-aware (M4 fix): prefer best-F1 epoch passing both thresholds; else linear-score best for diagnostic",
        "best_epoch": best_epoch,
        "best_gate_epoch": best_gate_epoch,  # -1 if no epoch passed both gates
        "best_score_epoch": best_score_epoch,
        "best_metrics": best_metrics,
        "history": history,
        "wall_clock_secs": wall_secs,
    }
    (CKPT_DIR / RUN_JSON).write_text(json.dumps(run_record, indent=2))
    logger.info("run summary: %s", CKPT_DIR / RUN_JSON)
    return 0


if __name__ == "__main__":
    sys.exit(main())
