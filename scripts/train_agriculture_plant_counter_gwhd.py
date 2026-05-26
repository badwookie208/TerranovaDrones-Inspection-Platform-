"""
Train ``PlantCounter`` on the GWHD-adapted dataset.

Produces a candidate checkpoint at::

    ml/training/agriculture/checkpoints/plant_counter-0.2.0-candidate.pt

(0.2.0 minor-bumped from the synthetic 0.1.0: dataset changed from
``plant_counter_synthetic_v1`` to ``plant_counter_gwhd_v1``.) The
stage suffix stays ``-candidate`` post-adoption per ADR-0006: GWHD is
WHEAT-ONLY and the validation split is held-out-SESSION not
held-out-customer-SITE; the latter is the prerequisite for ``-shadow``.

This trains from RANDOM init (not from the synthetic checkpoint). The
clean lineage matches the IRSAD precedent for solar
(``hotspot_unet-0.2.0-candidate``).

**CC-BY 4.0 attribution discipline** — per ADR-0006 every derived
artefact carries the David et al. (2020) citation. The
``training_run.json`` summary written here includes the verbatim
attribution paragraph.

Run::

    python scripts/train_agriculture_plant_counter_gwhd.py
"""
from __future__ import annotations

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
CANDIDATE_NAME = "plant_counter-0.2.0-candidate.pt"
DIAGNOSTIC_NAME = "plant_counter-0.2.0-diagnostic.pt"

DEFAULT_EPOCHS = 10
DEFAULT_BATCH_SIZE = 8
DEFAULT_LR = 1e-3
DEFAULT_WEIGHT_DECAY = 1e-4

# Promotion floor (added per 67th-follow-up M3 fix). Was missing from the
# canonical trainer; sibling trainers (ResNet18, Bayesian) had analogous gates
# but the lesson wasn't backported. The "predict-zero" baseline is the
# mean ground-truth count per tile (since predict-zero achieves MAE = E[gt]
# trivially). Any candidate must materially beat this floor.
# A reasonable predict-zero baseline for GWHD wheat tiles is around 4-5
# per the 38th-follow-up degenerate convergence data; we use 3.0 as a
# conservative floor that still requires the model to learn something.
PROMOTION_COUNT_MAE_FLOOR = 3.0

# Count-aware loss weight (added 2026-05-24 after thirty-seventh follow-up).
# Plain nn.MSELoss on sparse density maps converges to predict-zero-everywhere
# (>99% of pixels are zero; MSE rewards collapse). The combined loss
# ``mse(density) + LAMBDA_COUNT * |pred_count - gt_count|`` keeps the spatial
# objective while preventing the degenerate solution.
# Bumped 0.01 -> 0.05 on 2026-05-24 (fortieth follow-up retry): lambda=0.01
# was sufficient at 7k tiles but insufficient at 20k tiles (model collapsed
# to degenerate after epoch 1). Higher lambda upweights the count term to
# resist MSE-driven collapse on larger datasets.
LAMBDA_COUNT = 0.05


def _count_aware_loss(pred_density, gt_density, lam: float = LAMBDA_COUNT):
    """MSE on density map + lam * L1 on per-tile integrated count."""
    density_mse = nn.functional.mse_loss(pred_density, gt_density)
    pred_count = pred_density.sum(dim=(1, 2, 3))
    gt_count = gt_density.sum(dim=(1, 2, 3))
    count_l1 = (pred_count - gt_count).abs().mean()
    return density_mse + lam * count_l1, density_mse.detach(), count_l1.detach()


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _evaluate(
    model: PlantCounter,
    loader: DataLoader,
    device: torch.device,
    loss_fn: nn.Module,
) -> dict:
    """Compute val MSE on the density map + integrated-count MAE.

    For each tile we compute:
      * MSE on the (1, H, W) density map (the loss the model trains on).
      * integrated count = round(sum(density)) — both predicted and GT.
      * absolute error per tile -> aggregated to MAE + RMSE.
    """
    model.eval()
    total_loss = 0.0
    n_samples = 0
    abs_errors: list[float] = []
    sq_errors: list[float] = []
    pred_counts: list[int] = []
    gt_counts: list[int] = []
    with torch.no_grad():
        for batch in loader:
            inputs = batch["input"].to(device)
            density_gt = batch["density"].to(device)
            out = model(inputs)
            loss, _density_mse, _count_l1 = _count_aware_loss(
                out["density_map"], density_gt
            )
            total_loss += float(loss.detach().cpu()) * inputs.size(0)
            n_samples += inputs.size(0)

            # Per-tile integration -> count.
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

    val_loss = total_loss / max(n_samples, 1)
    mae = float(np.mean(abs_errors)) if abs_errors else 0.0
    rmse = float(np.sqrt(np.mean(sq_errors))) if sq_errors else 0.0
    return {
        "val_combined_loss": val_loss,  # was val_mse_density (pre-fix)
        "integrated_count_mae": mae,
        "integrated_count_rmse": rmse,
        "n_val_tiles": n_samples,
        "gt_count_mean": float(np.mean(gt_counts)) if gt_counts else 0.0,
        "pred_count_mean": float(np.mean(pred_counts)) if pred_counts else 0.0,
    }


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("train_agriculture_plant_counter_gwhd")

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
            "Empty split(s): train=%d val=%d. Run the adapter first.",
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

    # Random init — clean lineage; no synthetic pretrain (matches IRSAD
    # precedent for solar).
    model = PlantCounter(in_channels=3, base_channels=32).to(device)
    optimiser = torch.optim.AdamW(
        model.parameters(), lr=lr, weight_decay=weight_decay
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimiser, T_max=epochs
    )
    # Count-aware loss applied in-band via _count_aware_loss();
    # the bare nn.MSELoss() instance is kept around as a witness for
    # the run record's loss description.
    loss_fn = nn.MSELoss()

    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    epoch_records: list[dict] = []
    best_val_loss = float("inf")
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
        val_metrics = _evaluate(model, val_loader, device, loss_fn)
        lr_now = optimiser.param_groups[0]["lr"]
        ep_secs = time.perf_counter() - ep_start

        logger.info(
            "epoch=%d train_loss=%.6f (mse=%.6f count_l1=%.3f) "
            "val_loss=%.6f count_mae=%.3f gt=%.2f pred=%.2f lr=%.2e secs=%.1f",
            epoch, train_loss, train_density_mse, train_count_l1,
            val_metrics["val_combined_loss"],
            val_metrics["integrated_count_mae"],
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

        ckpt_path = CKPT_DIR / f"gwhd_epoch_{epoch:04d}.pt"
        torch.save(
            {"epoch": epoch, "model_state_dict": model.state_dict()},
            ckpt_path,
        )
        # Best-epoch by integrated_count_mae — the task-relevant metric.
        # Pre-fix used val_mse_density which always selected the degenerate
        # epoch (zero predictions trivially minimise the dominant MSE term).
        if val_metrics["integrated_count_mae"] < best_val_loss:
            best_val_loss = val_metrics["integrated_count_mae"]
            best_ckpt_path = ckpt_path

    wall_secs = time.perf_counter() - t0
    if best_ckpt_path is None:
        logger.error("no checkpoint produced")
        return 1
    # Promotion gate (67th-follow-up M3 fix): the canonical trainer had no
    # MAE floor; degenerate runs would silently overwrite 0.2.0-candidate.pt.
    # Sibling trainers (ResNet18, Bayesian) had this gate; backported here.
    promoted = best_val_loss < PROMOTION_COUNT_MAE_FLOOR
    if promoted:
        out_path = CKPT_DIR / CANDIDATE_NAME
        logger.info(
            "PROMOTED → %s (best MAE %.4f < floor %.4f)",
            out_path, best_val_loss, PROMOTION_COUNT_MAE_FLOOR,
        )
    else:
        out_path = CKPT_DIR / DIAGNOSTIC_NAME
        logger.warning(
            "NOT PROMOTED → %s (best MAE %.4f >= floor %.4f); diagnostic retained",
            out_path, best_val_loss, PROMOTION_COUNT_MAE_FLOOR,
        )
    out_path.write_bytes(best_ckpt_path.read_bytes())
    candidate_path = out_path

    run_record = {
        "promoted": promoted,
        "promotion_floor_mae": PROMOTION_COUNT_MAE_FLOOR,
        "candidate_checkpoint": str(candidate_path),
        "best_epoch": int(np.argmin([r["integrated_count_mae"] for r in epoch_records])),
        "best_integrated_count_mae": best_val_loss,
        "wall_clock_secs": wall_secs,
        "epochs": epoch_records,
        "data_root": str(DATA_ROOT),
        "device": "cpu",
        "batch_size": batch_size,
        "lr": lr,
        "weight_decay": weight_decay,
        "model": "PlantCounter(in_channels=3, base_channels=32)",
        "loss": f"MSE(density) + {LAMBDA_COUNT} * L1(integrated_count) — count-aware (fix for thirty-seventh follow-up degenerate convergence)",
        "lambda_count": LAMBDA_COUNT,
        "training_data_kind": (
            "plant_counter_gwhd_v1 (GWHD 2021 adapted via "
            "scripts/adapt_gwhd_to_npz.py per ADR-0006)"
        ),
        "stage": "candidate",
        "production_ready": False,
        "production_note": (
            "Real-data training on the GWHD wheat-head corpus. WHEAT ONLY — "
            "corn / soybean coverage is OUT OF SCOPE (Stage 2 per-tenant "
            "operator-collected adoption per ADR-0005 Candidate 6 / future "
            "ADR-0007 is the crop-coverage-correct path). Held-out split is "
            "session-level not customer-site-level. Stays at -candidate; "
            "-shadow requires held-out-customer-site evaluation per the cv-ml "
            "hard rule."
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
    (CKPT_DIR / "training_run.json").write_text(
        json.dumps(run_record, indent=2), encoding="utf-8"
    )
    logger.info("candidate checkpoint: %s", candidate_path)
    logger.info("run summary: %s", CKPT_DIR / "training_run.json")
    logger.info("wall-clock: %.1f s", wall_secs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
