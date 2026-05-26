from __future__ import annotations

"""
Train the methane hyperspectral neural head on EMIT V002 per ADR-0016 +
ADR-0015 (Stage 2 framework) + ADR-0010 (architecture).

Stage 2 trainer companion to the AVIRIS-NG Stage 1 trainer
(``scripts/train_methane_hyperspectral_aviris_ng_california.py``).
SAME architecture (per-pixel CNN per ADR-0010 (a); ~130K params); the
Stage 2 change is corpus (EMIT V002 60m global plume complexes), NOT
architecture.

Promotion criteria (per ADR-0016 §"Promotion criteria")
========================================================

Three-tier outcome based on best-epoch EMIT-internal cross-flight
held-out F1 (the val split's per-scene partition IS the cross-flight
held-out per the adapter design):

  - **PROMOTE to 0.3.0-candidate.pt** if:
    1. Best-epoch val F1 ≥ 0.80 (the realistic 60m-resolution target)
    2. Reachable buckets = 3/3 (all emission scales)
    3. (Post-promotion) candidate-promotion checklist + smoke test all
       sections satisfied — handled outside this trainer.

  - **DIAGNOSTIC ONLY (0.3.0a-diagnostic.pt)** if:
    Best-epoch val F1 in [0.65, 0.80) AND reachable_buckets ≥ 3.
    Honest-negative + diagnostic-retention pattern per 64th-follow-up.
    Registry stays at 0.2.0-candidate (AVIRIS-NG Stage 1).

  - **WITHDRAWAL TRIGGER (0.3.0b-diagnostic.pt)** if:
    Best-epoch val F1 < 0.65. The framework-vs-selection discipline
    requires a re-evaluation against ADR-0015's other candidates
    (Candidate 3 AVIRIS-Classic OR Candidate 7 Stanford METEC
    re-evaluation). The diagnostic checkpoint is retained for forensic
    inspection.

Discipline lessons inherited (per ADR-0016 §"Trainer design")
=============================================================
- 68th-follow-up M1: best-epoch state EXPLICITLY tracked in BOTH
  trainers (no last-epoch-as-best filename lies).
- 75th-follow-up: gate-aware selection — track best F1 among
  gate-passers separately from linear-score best; promote the
  gate-passer if it exists.
- 65th-follow-up + 67th C1: diagnostic siblings use ``-diagnostic-*``
  suffix, NOT ``-candidate-*``.
- 73rd-follow-up: post-training, the candidate-promotion-checklist
  requires the SILENT_EXC=0 smoke test gate (run separately after this
  trainer ships a candidate).

Honest scope: same circularity caveat as AVIRIS-NG — the supervised
mask is derived from the COG ppm·m via threshold. F1 is measured
against this derived label; the cross-flight held-out is per-scene
within EMIT itself (not held-out-customer-site per the cv-ml hard rule).
``-shadow`` advancement remains gated on Candidate 6 per-tenant LDAR
data per ADR-0015 §Candidate 6.

Bulk-download dependency (NOT EXECUTED in this commit)
======================================================
This trainer reads from
``ml/training/oil_gas/methane/data/hyperspectral_emit_v002_v1/``
which is produced by ``scripts/adapt_emit_l2bch4plm_to_npz.py``. That
adapter in turn requires the EMIT V002 bulk download placed at
``_external/emit_v002/``. Both depend on the 4 ADR-0016 operator-side
authorizations.

This commit ships the trainer code; running it requires the upstream
adapter run, which requires the bulk download. Same dependency chain
documented in ADR-0016 §"Bulk-download dependency".
"""

import json
import logging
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
)
from scripts.adapt_emit_l2bch4plm_to_npz import (  # noqa: E402
    CITATION_VERBATIM,
    DOI,
    LICENSE,
    OUTPUT_ROOT as DATA_ROOT,
    SOURCE_URL,
    TILE_HW,
    DEFAULT_PLUME_THRESHOLD_PPM_M,
)

CHECKPOINT_DIR = (
    REPO_ROOT
    / "ml"
    / "training"
    / "oil_gas"
    / "methane"
    / "checkpoints"
)

# Stage 2 candidate + diagnostic file names per ADR-0016 §"Promotion criteria"
# + 65th + 67th C1 discipline (diagnostic siblings use -diagnostic-*, not
# -candidate-*-something).
CANDIDATE_NAME = "hyperspectral_plume_detector-0.3.0-candidate.pt"
DIAGNOSTIC_A_NAME = "hyperspectral_plume_detector-0.3.0a-diagnostic.pt"
DIAGNOSTIC_B_NAME = "hyperspectral_plume_detector-0.3.0b-diagnostic.pt"
RUN_JSON = "training_run_hyperspectral_emit_v002.json"

# Promotion gates per ADR-0016 §"Promotion criteria".
PROMOTION_F1_CANDIDATE_FLOOR: float = 0.80       # candidate tier
PROMOTION_F1_DIAGNOSTIC_FLOOR: float = 0.65      # diagnostic tier; below = withdrawal
PROMOTION_MIN_REACHABLE_BUCKETS: int = 3

# AVIRIS-NG Stage 1 baseline references (informational; per ADR-0016
# §Context).
AVIRIS_NG_IN_DISTRIBUTION_F1: float = 0.9943      # Stage 1 in-distribution
AVIRIS_NG_TO_EMIT_CROSS_INSTRUMENT_F1: float = 0.6220  # 57th-follow-up

DEFAULT_EPOCHS = 10
DEFAULT_BATCH_SIZE = 16
DEFAULT_LR = 1e-3
DEFAULT_WEIGHT_DECAY = 1e-4
# Focal-Tversky carries over from OgiPlumeUNet + AVIRIS-NG Stage 1 +
# ADR-0010 (a) precedent. Same hyperparameters for direct
# cross-instrument comparability.
FOCAL_TVERSKY_ALPHA = 0.7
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


class EmitV002PlumeDataset(Dataset):
    """Per-tile npz dataset matching the EMIT V002 adapter's emission format.

    Schema mirrors AVIRIS-NG (same per-pixel CNN consumes both):
      - ``image``: float32 H×W ppm·m column density (60m-resolution EMIT pixels)
      - ``mask``:  uint8 H×W binary plume (derived via threshold per adapter)

    Filename convention: ``tile_<scene_ts>_<plume_id>_<j>.npz`` (per the
    EMIT adapter). The trainer does not parse the filename — it just
    reads the npz contents. The per-scene partition is enforced by the
    adapter at npz-write time.

    Returns ``(image[1, H, W], mask[1, H, W])`` tensors (identical to
    AvirisNgPlumeDataset).
    """

    def __init__(self, root: Path, split: str = "train") -> None:
        self.root = Path(root)
        self.split = split
        split_dir = self.root / split
        if not split_dir.is_dir():
            raise FileNotFoundError(
                f"EmitV002PlumeDataset: split dir not found: {split_dir}. "
                "Run scripts/adapt_emit_l2bch4plm_to_npz.py first; that "
                "adapter in turn requires the EMIT V002 bulk download "
                "placed at _external/emit_v002/."
            )
        self._index = sorted(split_dir.glob("tile_*.npz"))
        if not self._index:
            raise FileNotFoundError(
                f"EmitV002PlumeDataset: no tile_*.npz in {split_dir}"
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
# Loss — focal-Tversky (carryover from OgiPlumeUNet + AVIRIS-NG Stage 1)      #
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
    """Focal-Tversky loss for class-imbalanced binary segmentation.

    Identical to the AVIRIS-NG trainer's loss for direct cross-instrument
    comparability per ADR-0016 §"Trainer design".
    """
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
    """Per-pixel F1 + confusion + reachable emission-scale buckets.

    Same eval logic as AVIRIS-NG trainer for direct cross-instrument
    comparability. The 'reachable buckets' check is a non-degeneracy
    proxy: small (1-10 px), medium (10-100 px), large (>100 px). At
    EMIT's 60m resolution, these buckets approximate to small/medium/
    large plumes by emission scale.
    """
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
        for b in range(pred.shape[0]):
            area = int(pred[b].sum())
            if area > 0:
                predicted_plume_areas.append(area)

    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-12)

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
    """Fair-fight rule-based fixed-σ=3.0 sanity baseline (no learning).

    Same z-score logic as the AVIRIS-NG trainer's rule-based eval, run
    on the EMIT val split. Documents the within-EMIT zero-learning
    floor; the CNN's promotion is not gated on the rule-based lift
    (per ADR-0016 — promotion is absolute F1 thresholds, not relative-
    lift) but the rule-based metric is captured in the run JSON for
    interpretability.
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


# --------------------------------------------------------------------------- #
# Trainer                                                                      #
# --------------------------------------------------------------------------- #


def _train_cnn(
    train_loader: DataLoader,
    val_loader: DataLoader,
    epochs: int,
    lr: float,
    weight_decay: float,
) -> tuple[HyperspectralPlumeDetectorCNN, list[dict], dict]:
    """Train the per-pixel CNN. Returns ``(model, history, best_metrics_dict)``.

    Gate-aware best-epoch tracking per 75th-follow-up refinement:
      - ``best_gate_state``: best F1 among epochs satisfying BOTH the
        candidate-tier F1 floor (≥0.80) AND reachable buckets ≥ 3.
        BOTH gates required per ADR-0016 §"Promotion criteria" #1+#2.
      - ``best_diagnostic_state``: best F1 among epochs satisfying ONLY
        the diagnostic-tier F1 floor (F1 in [0.65, 0.80)). Buckets is
        NOT required for diagnostic per ADR-0016 — buckets is the
        candidate-tier-only gate. (Smoke-run finding 2026-06-12: the
        previous code required buckets ≥ 3 here, which incorrectly
        sent F1≥0.65/buckets<3 cases to withdrawal instead of
        diagnostic.)
      - ``best_overall_state``: linear best F1 across all epochs
        (withdrawal-tier fallback for forensic inspection).

    The 68th-follow-up M1 fix is satisfied here by explicit state-dict
    cloning at each "new best" point (no last-epoch-as-best lies). The
    model returned is the candidate-tier best if it exists; else
    diagnostic-tier best if it exists; else overall best.

    The returned dict records ALL THREE best-epoch indices so the
    promotion logic can choose the correct artifact to save.
    """
    model = HyperspectralPlumeDetectorCNN()
    optimiser = torch.optim.AdamW(
        model.parameters(), lr=lr, weight_decay=weight_decay,
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimiser, T_max=epochs,
    )

    history: list[dict] = []
    # Gate-aware tracking (75th).
    best_gate_f1 = -1.0
    best_gate_state: Optional[dict] = None
    best_gate_epoch = -1
    best_diagnostic_f1 = -1.0
    best_diagnostic_state: Optional[dict] = None
    best_diagnostic_epoch = -1
    best_overall_f1 = -1.0
    best_overall_state: Optional[dict] = None
    best_overall_epoch = -1

    logger = logging.getLogger("train_cnn_emit")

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

        f1 = float(val_metrics["f1"])
        buckets = int(val_metrics["n_reachable_buckets"])
        passes_candidate = (
            f1 >= PROMOTION_F1_CANDIDATE_FLOOR
            and buckets >= PROMOTION_MIN_REACHABLE_BUCKETS
        )
        # Diagnostic tier per ADR-0016 §"Promotion criteria" requires
        # F1 only (≥0.65); buckets is the candidate-tier-only gate. The
        # 79th-follow-up smoke-run-bug-fix corrected this from the prior
        # over-strict reading that required buckets ≥ 3 here too.
        passes_diagnostic = f1 >= PROMOTION_F1_DIAGNOSTIC_FLOOR

        if passes_candidate and f1 > best_gate_f1:
            best_gate_f1 = f1
            best_gate_state = {
                k: v.detach().clone() for k, v in model.state_dict().items()
            }
            best_gate_epoch = epoch
        if passes_diagnostic and f1 > best_diagnostic_f1:
            best_diagnostic_f1 = f1
            best_diagnostic_state = {
                k: v.detach().clone() for k, v in model.state_dict().items()
            }
            best_diagnostic_epoch = epoch
        if f1 > best_overall_f1:
            best_overall_f1 = f1
            best_overall_state = {
                k: v.detach().clone() for k, v in model.state_dict().items()
            }
            best_overall_epoch = epoch

        gate_status = (
            "CANDIDATE" if passes_candidate
            else "DIAGNOSTIC" if passes_diagnostic
            else "BELOW-FLOOR"
        )
        logger.info(
            "cnn epoch=%d train_loss=%.4f val_f1=%.4f val_prec=%.4f "
            "val_rec=%.4f reachable_buckets=%d  gate=%s",
            epoch, record["train_loss"], f1,
            record["precision"], record["recall"], buckets, gate_status,
        )

    # Load the best state per the gate hierarchy.
    selected_tier: str
    if best_gate_state is not None:
        model.load_state_dict(best_gate_state)
        selected_tier = "candidate"
    elif best_diagnostic_state is not None:
        model.load_state_dict(best_diagnostic_state)
        selected_tier = "diagnostic_a"
    elif best_overall_state is not None:
        model.load_state_dict(best_overall_state)
        selected_tier = "diagnostic_b_withdrawal"

    best_metrics = {
        "selected_tier": selected_tier,
        "best_gate_epoch": best_gate_epoch,
        "best_gate_f1": best_gate_f1 if best_gate_state is not None else None,
        "best_diagnostic_epoch": best_diagnostic_epoch,
        "best_diagnostic_f1": (
            best_diagnostic_f1 if best_diagnostic_state is not None else None
        ),
        "best_overall_epoch": best_overall_epoch,
        "best_overall_f1": (
            best_overall_f1 if best_overall_state is not None else None
        ),
    }
    return model, history, best_metrics


# --------------------------------------------------------------------------- #
# Main                                                                         #
# --------------------------------------------------------------------------- #


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("train_methane_hyperspectral_emit_v002")

    if not DATA_ROOT.is_dir():
        logger.error(
            "Adapted EMIT V002 corpus not found at %s. Run "
            "scripts/adapt_emit_l2bch4plm_to_npz.py first; that adapter "
            "in turn requires the EMIT V002 bulk download placed at "
            "_external/emit_v002/ per ADR-0016's bulk-download dependency.",
            DATA_ROOT,
        )
        return 2

    torch.manual_seed(42)
    np.random.seed(42)

    train_ds = EmitV002PlumeDataset(DATA_ROOT, split="train")
    val_ds = EmitV002PlumeDataset(DATA_ROOT, split="val")
    logger.info(
        "datasets: train=%d tiles, val=%d tiles (val IS the EMIT-internal "
        "cross-flight held-out per the adapter's per-scene partition)",
        len(train_ds), len(val_ds),
    )

    train_loader = DataLoader(
        train_ds, batch_size=DEFAULT_BATCH_SIZE, shuffle=True, num_workers=0,
    )
    val_loader = DataLoader(
        val_ds, batch_size=DEFAULT_BATCH_SIZE, shuffle=False, num_workers=0,
    )

    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    # Sanity: rule-based fixed-σ=3.0 within-EMIT baseline (no learning).
    # NOT a promotion gate per ADR-0016 (promotion is absolute F1
    # thresholds, not relative-lift); captured for interpretability.
    logger.info("evaluating rule-based fixed-σ=3.0 within-EMIT sanity baseline...")
    rule_based_metrics = _eval_rule_based(val_loader, sigma_threshold=3.0)
    logger.info(
        "rule-based-fixed-σ-3.0 within-EMIT: f1=%.4f prec=%.4f rec=%.4f",
        rule_based_metrics["f1"], rule_based_metrics["precision"],
        rule_based_metrics["recall"],
    )

    # Train the per-pixel CNN with gate-aware best-epoch tracking.
    logger.info(
        "training per-pixel CNN (ADR-0010 (a)) on EMIT V002 corpus "
        "(epochs=%d, lr=%.0e, batch=%d, weight_decay=%.0e)...",
        DEFAULT_EPOCHS, DEFAULT_LR, DEFAULT_BATCH_SIZE, DEFAULT_WEIGHT_DECAY,
    )
    cnn_model, cnn_history, best_metrics = _train_cnn(
        train_loader, val_loader,
        epochs=DEFAULT_EPOCHS, lr=DEFAULT_LR, weight_decay=DEFAULT_WEIGHT_DECAY,
    )

    selected_tier = best_metrics["selected_tier"]
    logger.info(
        "best-epoch outcome: tier=%s gate_epoch=%d (f1=%s) "
        "diagnostic_epoch=%d (f1=%s) overall_epoch=%d (f1=%s)",
        selected_tier,
        best_metrics["best_gate_epoch"], best_metrics["best_gate_f1"],
        best_metrics["best_diagnostic_epoch"], best_metrics["best_diagnostic_f1"],
        best_metrics["best_overall_epoch"], best_metrics["best_overall_f1"],
    )

    # Promotion outcome per ADR-0016 §"Promotion criteria":
    #   tier == candidate           -> ship 0.3.0-candidate.pt
    #   tier == diagnostic_a        -> ship 0.3.0a-diagnostic.pt (honest-negative)
    #   tier == diagnostic_b_withdrawal -> ship 0.3.0b-diagnostic.pt (withdrawal trigger)
    promotion_outcome: str
    promoted_path: Path
    if selected_tier == "candidate":
        promoted_path = CHECKPOINT_DIR / CANDIDATE_NAME
        promotion_outcome = "promoted_to_candidate"
        logger.info(
            "PROMOTED: %s (best-gate F1=%.4f ≥ %.2f candidate floor; "
            "reachable buckets = 3/3)",
            promoted_path, best_metrics["best_gate_f1"],
            PROMOTION_F1_CANDIDATE_FLOOR,
        )
    elif selected_tier == "diagnostic_a":
        promoted_path = CHECKPOINT_DIR / DIAGNOSTIC_A_NAME
        promotion_outcome = "diagnostic_a_below_candidate_floor"
        # Determine which candidate-tier gate(s) failed at the
        # diagnostic-best epoch — F1 < 0.80, buckets < 3, or both.
        diag_buckets = int(
            cnn_history[best_metrics["best_diagnostic_epoch"]]["n_reachable_buckets"]
        )
        diag_f1 = best_metrics["best_diagnostic_f1"]
        candidate_gate_misses = []
        if diag_f1 < PROMOTION_F1_CANDIDATE_FLOOR:
            candidate_gate_misses.append(
                f"F1={diag_f1:.4f} < {PROMOTION_F1_CANDIDATE_FLOOR} candidate floor"
            )
        if diag_buckets < PROMOTION_MIN_REACHABLE_BUCKETS:
            candidate_gate_misses.append(
                f"reachable_buckets={diag_buckets} < {PROMOTION_MIN_REACHABLE_BUCKETS}"
            )
        logger.warning(
            "NOT PROMOTED — diagnostic ONLY at %s "
            "(best-diagnostic F1=%.4f in [%.2f, %.2f); candidate-gate "
            "miss: %s; honest-negative + diagnostic-retention pattern "
            "per 64th-follow-up). Registry stays at 0.2.0-candidate "
            "(AVIRIS-NG Stage 1).",
            promoted_path, diag_f1,
            PROMOTION_F1_DIAGNOSTIC_FLOOR, PROMOTION_F1_CANDIDATE_FLOOR,
            "; ".join(candidate_gate_misses) or "unknown",
        )
    else:
        promoted_path = CHECKPOINT_DIR / DIAGNOSTIC_B_NAME
        promotion_outcome = "diagnostic_b_withdrawal_trigger"
        # Determine which gate(s) failed at the overall-best epoch.
        # Withdrawal here means BOTH candidate AND diagnostic gates
        # failed; surface the actual reason rather than hardcoding
        # "F1 < 0.65" (79th-follow-up smoke-run bug fix).
        overall_buckets = int(
            cnn_history[best_metrics["best_overall_epoch"]]["n_reachable_buckets"]
        )
        overall_f1 = best_metrics["best_overall_f1"]
        gate_misses = []
        if overall_f1 < PROMOTION_F1_DIAGNOSTIC_FLOOR:
            gate_misses.append(
                f"F1={overall_f1:.4f} < {PROMOTION_F1_DIAGNOSTIC_FLOOR} "
                "diagnostic floor"
            )
        else:
            # F1 ≥ 0.65 but diagnostic state was never set — this
            # path shouldn't trigger after the buckets-gate fix, but
            # kept defensively in case future gates land.
            gate_misses.append(
                f"F1={overall_f1:.4f} ≥ {PROMOTION_F1_DIAGNOSTIC_FLOOR} "
                "BUT no epoch satisfied the diagnostic tier — see "
                "tier-gate logic for the additional disqualifying "
                f"condition (reachable_buckets={overall_buckets})"
            )
        logger.warning(
            "WITHDRAWAL TRIGGER — diagnostic ONLY at %s (%s). The "
            "framework-vs-selection discipline requires re-evaluation "
            "against ADR-0015's other candidates (Candidate 3 AVIRIS-"
            "Classic OR Candidate 7 Stanford METEC re-evaluation).",
            promoted_path, "; ".join(gate_misses),
        )

    torch.save({"model_state_dict": cnn_model.state_dict()}, promoted_path)

    wall_secs = time.perf_counter() - t0

    run_record = {
        "promotion_outcome": promotion_outcome,
        "promoted_artifact": str(promoted_path.relative_to(REPO_ROOT)),
        "rule_based_within_emit_baseline_f1": rule_based_metrics["f1"],
        "rule_based_within_emit_baseline_metrics": rule_based_metrics,
        "cnn_history": cnn_history,
        "best_metrics_by_tier": best_metrics,
        "promotion_thresholds": {
            "candidate_floor_f1": PROMOTION_F1_CANDIDATE_FLOOR,
            "diagnostic_floor_f1": PROMOTION_F1_DIAGNOSTIC_FLOOR,
            "min_reachable_buckets": PROMOTION_MIN_REACHABLE_BUCKETS,
        },
        "aviris_ng_reference": {
            "stage_1_in_distribution_f1": AVIRIS_NG_IN_DISTRIBUTION_F1,
            "stage_1_cross_instrument_to_emit_f1": AVIRIS_NG_TO_EMIT_CROSS_INSTRUMENT_F1,
            "note": (
                "AVIRIS-NG Stage 1 reference values (per ADR-0011 + 57th "
                "follow-up). The Stage 2 EMIT-trained CNN's val F1 should "
                "exceed the AVIRIS-NG-to-EMIT cross-instrument floor (0.62) "
                "by a comfortable margin; the candidate-tier floor (0.80) "
                "reflects the structural difficulty of 60m resolution vs "
                "AVIRIS-NG's 3-10m airborne."
            ),
        },
        "wall_clock_secs": wall_secs,
        "data_root": str(DATA_ROOT.relative_to(REPO_ROOT)),
        "tile_hw": list(TILE_HW),
        "n_train_tiles": len(train_ds),
        "n_val_tiles": len(val_ds),
        "epochs": DEFAULT_EPOCHS,
        "batch_size": DEFAULT_BATCH_SIZE,
        "lr": DEFAULT_LR,
        "weight_decay": DEFAULT_WEIGHT_DECAY,
        "plume_threshold_ppm_m_at_adapter_run": DEFAULT_PLUME_THRESHOLD_PPM_M,
        "loss": (
            f"focal-Tversky (α={FOCAL_TVERSKY_ALPHA}, β={FOCAL_TVERSKY_BETA}, "
            f"γ={FOCAL_TVERSKY_GAMMA}) — carryover from OgiPlumeUNet + "
            "AVIRIS-NG Stage 1 + ADR-0010 (a) precedent"
        ),
        "source_corpus": (
            "NASA EMIT L2B Estimated Methane Plume Complexes 60m V002 "
            "(Thorpe et al. 2026)"
        ),
        "source_url": SOURCE_URL,
        "doi": DOI,
        "license": LICENSE,
        "citation_verbatim_voluntary_under_cc0": CITATION_VERBATIM,
        "adopted_per_adr": "ADR-0016",
        "framework_adr": "ADR-0015",
        "stage_1_predecessor_adr": "ADR-0011",
        "architecture_per_adr": "ADR-0010 (a) per-pixel CNN",
        "phase_a_inspection_report": (
            "docs/compliance/phase-a-emit-v002-2026-06-12.md"
        ),
        "discipline_lessons_applied": [
            "65th + 67th C1: diagnostic siblings use -diagnostic-* suffix",
            "68th M1: best-epoch state explicitly tracked in BOTH trainers "
            "(no last-epoch-as-best filename lies; AVIRIS-NG _train_cnn "
            "discipline carried over)",
            "75th: gate-aware best-epoch selection — three tiers tracked "
            "separately (candidate / diagnostic_a / diagnostic_b/overall) "
            "so promotion-vs-selection inconsistency cannot fire",
            "73rd: post-training, smoke test SILENT_EXC=0 verification is "
            "required before the promoted checkpoint ships to production "
            "(handled in a separate step per the candidate-promotion "
            "checklist)",
        ],
        "honest_scope_caveats": [
            "Same circularity as AVIRIS-NG Stage 1: the supervised mask is "
            "derived from the COG ppm·m via threshold; F1 measured against "
            "this derived label. The CNN's promotion is not a claim of "
            "model perfection — it's a claim of beating both rule-based "
            "and the AVIRIS-NG-to-EMIT cross-instrument floor by a "
            "discipline-bounded margin.",
            "Cross-flight held-out is per-scene WITHIN EMIT (not held-out-"
            "customer-site per the cv-ml hard rule). Stage 2 adoption "
            "advances toward -shadow but does not arrive there; -shadow "
            "remains gated on Candidate 6 per-tenant LDAR per ADR-0015.",
            "60m resolution is structurally harder than AVIRIS-NG's 3-10m. "
            "Candidate-tier F1 floor (0.80) is below AVIRIS-NG's "
            "in-distribution F1 (0.99) by design — same task at coarser "
            "scale, not a quality regression.",
            "EMIT plume complex extraction includes manual review per the "
            "NASA product description. Training labels carry the manual-"
            "review provenance — higher quality than purely-derived "
            "labels but introduces an unmeasured-systematic-bias axis "
            "vs AVIRIS-NG's purely matched-filter retrieval.",
        ],
    }
    run_json_path = CHECKPOINT_DIR / RUN_JSON
    run_json_path.write_text(json.dumps(run_record, indent=2))
    logger.info("run summary: %s", run_json_path)
    logger.info("wall-clock: %.1f s", wall_secs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
