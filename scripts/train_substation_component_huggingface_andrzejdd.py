from __future__ import annotations

"""
Train ``ComponentClassifier`` on the HuggingFace AndrzejDD adapted corpus
per ADR-0007.

Calls the existing ``ml.training.substation.component_classifier_train.train()``
entrypoint with the cfg dict it expects, then runs a post-training
promotion check:

  - Best-epoch val accuracy MUST exceed the synthetic-corpus-trained
    ``component_classifier-0.1.0-candidate`` baseline (top-1 = 1.000 on
    its own degenerate val split per the model card; the meaningful
    comparison is "val accuracy on the real HF corpus is materially
    above chance and the confusion matrix is non-degenerate").
  - The 10-class confusion matrix must NOT collapse to predict-one-class
    (the analogue of the agriculture predict-zero failure mode from the
    37th audit-doc follow-up).

If both checks pass, write the candidate as
``component_classifier-0.2.0-candidate.pt``. Otherwise preserve diagnostic
checkpoints + report honest negative.

CC + Apache-2.0 attribution discipline maintained throughout per ADR-0007.
"""

import json
import logging
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.substation.models.component_classifier import (  # noqa: E402
    ComponentClassifier,
)
from ml.training.substation.component_classifier_train import (  # noqa: E402
    CHECKPOINT_DIR,
    SubstationComponentDataset,
    train,
)
from scripts.adapt_huggingface_andrzejdd_to_npz import (  # noqa: E402
    ATTRIBUTION_VERBATIM,
    CATCH_ALL_CLASS_IDX,
    LICENSE,
    OUTPUT_ROOT as DATA_ROOT,
    PLATFORM_CLASS_NAMES,
    SOURCE_TO_PLATFORM_CLASS,
    SOURCE_URL,
)

CANDIDATE_NAME = "component_classifier-0.2.0-candidate.pt"
RUN_JSON = "training_run_huggingface_andrzejdd.json"

# Raw top-1 accuracy is gameable on this corpus because the platform's
# `insulator` class absorbs 60% of all tiles (Porcelain pin + Glass disc
# insulator dominate the source distribution per the adapter inspection
# 2026-05-25). A trivial "predict insulator" classifier scores ~60% raw
# top-1 on this val split. Instead, promotion uses BALANCED ACCURACY over
# the 6 covered platform classes (mean of per-class recall), which is
# random-baseline 1/6 ≈ 0.167. A meaningful candidate must materially
# exceed this random per-class baseline.
#
# Promotion threshold here: best-epoch balanced accuracy (over covered
# classes only) >= 0.30 AND at least 6 of 10 classes reachable in the
# confusion matrix. The 4 uncovered classes (bushing,
# transformer_radiator, conductor — confirmed zero source-class coverage)
# are excluded from the balanced-accuracy denominator since no training
# signal exists for them.
PROMOTION_BALANCED_ACC_THRESHOLD = 0.30
PROMOTION_MIN_REACHABLE_CLASSES = 6  # 6 of 10 are covered by source classes

# Covered class indices: derived from the adapter's SOURCE_TO_PLATFORM_CLASS
# (the single source of truth) at module import time, with the catch-all
# `unknown` class excluded. Per 67th-follow-up MS2 fix — previously a
# hardcoded magic-int tuple that would silently drift if the source mapping
# changed.
COVERED_PLATFORM_CLASS_INDICES: tuple[int, ...] = tuple(
    sorted(set(SOURCE_TO_PLATFORM_CLASS.values()) - {CATCH_ALL_CLASS_IDX})
)
# At 2026-05-25 adapter state this resolves to (1, 2, 3, 5, 6, 8) =
# ct_pt, breaker, disconnect_switch, transformer_tank, insulator, arrester.
# Uncovered: bushing(0), transformer_radiator(4), conductor(7).
# Excluded as catch-all: unknown(9).

# Inverse-frequency class weights derived from the 2026-05-25 train-split
# bbox count audit (see ATTRIBUTION_VERBATIM dataset). Zero for uncovered
# classes so the loss has no gradient signal for them. Capped at 10.0 so
# the heaviest under-represented class (transformer_tank, 1.7k samples)
# doesn't dominate gradients.
DEFAULT_CLASS_WEIGHTS: list[float] = [
    0.0,   # bushing             — uncovered, zero training samples
    3.0,   # ct_pt               — 8.6k samples (medium)
    6.0,   # breaker             — 3.3k samples (small)
    1.0,   # disconnect_switch   — 27k samples (large; baseline weight)
    0.0,   # transformer_radiator — uncovered
    10.0,  # transformer_tank    — 1.7k samples (smallest covered class)
    0.3,   # insulator           — 86k samples (dominant; down-weight)
    0.0,   # conductor           — uncovered
    4.0,   # arrester            — 6k samples (medium)
    2.0,   # unknown             — 11k samples (medium)
]

DEFAULT_EPOCHS = 10
DEFAULT_BATCH_SIZE = 32
DEFAULT_LR = 1e-3


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


@torch.no_grad()
def _evaluate_full(
    ckpt_path: Path,
    val_root: Path,
    *,
    batch_size: int = 32,
    in_channels: int = 1,
) -> dict:
    """Load a checkpoint and compute val top-1 + per-class confusion."""
    device = torch.device("cpu")
    model = ComponentClassifier(in_channels=in_channels).to(device)
    state = torch.load(ckpt_path, weights_only=True, map_location="cpu")
    model.load_state_dict(state["model_state_dict"])
    model.eval()

    ds = SubstationComponentDataset(val_root, split="val")
    loader = DataLoader(ds, batch_size=batch_size, shuffle=False, num_workers=0)

    n_classes = len(PLATFORM_CLASS_NAMES)
    confusion = np.zeros((n_classes, n_classes), dtype=np.int64)
    n_total = 0
    n_correct = 0
    for inputs, targets in loader:
        out = model(inputs)
        preds = out["class_logits"].argmax(dim=1).cpu().numpy()
        gts = targets.cpu().numpy()
        for p, g in zip(preds, gts):
            confusion[int(g), int(p)] += 1
            n_total += 1
            if int(p) == int(g):
                n_correct += 1

    top1 = float(n_correct) / max(n_total, 1)
    per_class_recall = []
    per_class_precision = []
    for c in range(n_classes):
        row_sum = int(confusion[c, :].sum())
        col_sum = int(confusion[:, c].sum())
        recall = float(confusion[c, c]) / row_sum if row_sum > 0 else float("nan")
        precision = float(confusion[c, c]) / col_sum if col_sum > 0 else float("nan")
        per_class_recall.append(recall)
        per_class_precision.append(precision)

    reachable_classes = int(np.sum(confusion.sum(axis=0) > 0))

    # Balanced accuracy over the 6 covered platform classes.
    covered_recalls = [
        per_class_recall[i]
        for i in COVERED_PLATFORM_CLASS_INDICES
        if not np.isnan(per_class_recall[i])
    ]
    balanced_acc_covered = (
        float(np.mean(covered_recalls)) if covered_recalls else 0.0
    )

    return {
        "val_top1": top1,
        "balanced_acc_covered_classes": balanced_acc_covered,
        "n_val": n_total,
        "confusion_matrix": confusion.tolist(),
        "per_class_recall": per_class_recall,
        "per_class_precision": per_class_precision,
        "reachable_classes": reachable_classes,
    }


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("train_substation_component_huggingface_andrzejdd")

    if not DATA_ROOT.is_dir():
        logger.error(
            "Adapted corpus not found at %s. Run scripts/adapt_huggingface_andrzejdd_to_npz.py first.",
            DATA_ROOT,
        )
        return 2

    torch.manual_seed(42)
    np.random.seed(42)

    cfg = {
        "data_root": str(DATA_ROOT),
        "epochs": DEFAULT_EPOCHS,
        "batch_size": DEFAULT_BATCH_SIZE,
        "lr": DEFAULT_LR,
        "device": "cpu",
        "in_channels": 1,
        "num_workers": 0,
        "weight_decay": 1e-4,
        "checkpoint_every": 1,
        "class_weights": DEFAULT_CLASS_WEIGHTS,
    }
    logger.info("cfg: %s", json.dumps(cfg, indent=2))

    t0 = time.perf_counter()
    train(cfg)
    wall_secs = time.perf_counter() - t0
    logger.info("training complete; wall_clock=%.1fs", wall_secs)

    # Find all per-epoch checkpoints and evaluate to find best.
    epoch_ckpts = sorted(CHECKPOINT_DIR.glob("epoch_*.pt"))
    if not epoch_ckpts:
        logger.error("no epoch checkpoints produced at %s", CHECKPOINT_DIR)
        return 1

    # Gate-aware selection per 67th-follow-up MS3 fix. Previously the
    # selection was by balanced_acc only; promotion gate is AND of two
    # thresholds. Could pick an epoch with best balanced_acc but
    # reachable_classes < PROMOTION_MIN_REACHABLE_CLASSES (degenerate
    # confusion), then refuse to promote it while a different epoch
    # passed both gates. Track BOTH:
    #   - best_gate_*: best balanced_acc AMONG epochs passing both gates
    #   - best_score_*: best balanced_acc overall (diagnostic fallback)
    best_gate_balanced_acc = -1.0
    best_gate_record: dict | None = None
    best_gate_ckpt_path: Path | None = None
    best_score_balanced_acc = -1.0
    best_score_record: dict | None = None
    best_score_ckpt_path: Path | None = None
    all_records = []
    for ckpt_path in epoch_ckpts:
        rec = _evaluate_full(ckpt_path, DATA_ROOT, batch_size=cfg["batch_size"])
        rec["checkpoint"] = str(ckpt_path.relative_to(REPO_ROOT))
        all_records.append(rec)
        passes_gate = (
            rec["balanced_acc_covered_classes"] >= PROMOTION_BALANCED_ACC_THRESHOLD
            and rec["reachable_classes"] >= PROMOTION_MIN_REACHABLE_CLASSES
        )
        if passes_gate and rec["balanced_acc_covered_classes"] > best_gate_balanced_acc:
            best_gate_balanced_acc = rec["balanced_acc_covered_classes"]
            best_gate_record = rec
            best_gate_ckpt_path = ckpt_path
        if rec["balanced_acc_covered_classes"] > best_score_balanced_acc:
            best_score_balanced_acc = rec["balanced_acc_covered_classes"]
            best_score_record = rec
            best_score_ckpt_path = ckpt_path
        logger.info(
            "ckpt=%s val_top1=%.4f balanced_acc_covered=%.4f reachable=%d gate=%s",
            ckpt_path.name, rec["val_top1"],
            rec["balanced_acc_covered_classes"], rec["reachable_classes"],
            "PASS" if passes_gate else "FAIL",
        )

    promote = best_gate_record is not None
    if promote:
        best_ckpt_path = best_gate_ckpt_path
        best_record = best_gate_record
        best_balanced_acc = best_gate_balanced_acc
    elif best_score_record is not None:
        best_ckpt_path = best_score_ckpt_path
        best_record = best_score_record
        best_balanced_acc = best_score_balanced_acc
    else:
        logger.error("no checkpoints evaluated")
        return 1

    if promote:
        candidate_path = CHECKPOINT_DIR / CANDIDATE_NAME
        shutil.copyfile(best_ckpt_path, candidate_path)
        logger.info(
            "PROMOTED — candidate written: %s (balanced_acc_covered=%.4f >= %.2f threshold)",
            candidate_path, best_balanced_acc, PROMOTION_BALANCED_ACC_THRESHOLD,
        )
    else:
        logger.warning(
            "NOT PROMOTED — best balanced_acc_covered=%.4f vs threshold=%.2f; "
            "reachable_classes=%d vs min=%d; diagnostic checkpoints preserved.",
            best_balanced_acc, PROMOTION_BALANCED_ACC_THRESHOLD,
            best_record["reachable_classes"], PROMOTION_MIN_REACHABLE_CLASSES,
        )

    run_record = {
        "best_balanced_acc_covered_classes": best_balanced_acc,
        "best_val_top1_at_best_ckpt": best_record["val_top1"],
        "best_checkpoint": str(best_ckpt_path.relative_to(REPO_ROOT)),
        "promoted_to_candidate": promote,
        "promotion_threshold_balanced_acc": PROMOTION_BALANCED_ACC_THRESHOLD,
        "promotion_min_reachable_classes": PROMOTION_MIN_REACHABLE_CLASSES,
        "covered_platform_class_indices": list(COVERED_PLATFORM_CLASS_INDICES),
        "best_record": best_record,
        "all_records": all_records,
        "wall_clock_secs": wall_secs,
        "data_root": str(DATA_ROOT),
        "cfg": cfg,
        "platform_class_names": list(PLATFORM_CLASS_NAMES),
        "source_corpus": "HuggingFace AndrzejDD/15-class-Substation-Equipment",
        "source_url": SOURCE_URL,
        "license": LICENSE,
        "attribution_verbatim_apache_2_0": ATTRIBUTION_VERBATIM,
        "adopted_per_adr": "ADR-0007",
    }
    run_json_path = CHECKPOINT_DIR / RUN_JSON
    run_json_path.write_text(json.dumps(run_record, indent=2))
    logger.info("run summary: %s", run_json_path)
    return 0 if promote else 0  # always exit 0 — honest-negative is also a complete workstream


if __name__ == "__main__":
    sys.exit(main())
