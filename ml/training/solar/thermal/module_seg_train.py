from __future__ import annotations

"""
Trainer for ``ModuleSegmenter`` — panel-row segmentation on Permian thermal frames.

In-package trainer, **no ``__main__``** — the driver
``scripts/train_module_segmenter_permian.py`` owns ``main()``. House convention;
mirrors ``hotspot_train.py``.

Corpora (ADR-0032 — tiles are derived from confidential imagery, never committed):

* ``permian_modules_v1`` — 49 train / 12 val. **83% January**: diagonal rows,
  panels colder than ground, and **no module more than 6.1σ above its
  neighbours**. Effectively a fault-free corpus, in the wrong season.
* ``block072_rows_v1`` — 24 train / 9 val. July, horizontal rows, built from the
  frames the shipped model demonstrably gets wrong (recall **0.386** inside
  operator-marked faults vs **0.671** elsewhere).

``train()`` takes a **list** of training roots for exactly that reason: season and
fault-presence are two different gaps, and closing both means drawing on both
corpora. The val root is passed separately, so the held-out bar can come from one
corpus while training draws on several.

**73 training frames across both corpora.** That is small, and the design answers
to it:

* **Augmentation is mandatory here, unlike ``hotspot_train``.** That trainer has
  none and doesn't need it — 4,002 IRSAD chips. We have dozens of frames, and
  worse, the rows appear in exactly **two orientations**: horizontal (July) and
  diagonal (January). Without rotation the model memorises those two and calls it
  a day. The original U-Net trained on ~30 images with heavy augmentation; this is
  the same regime.
* **``base_channels=16``** (half of HotspotUNet). Panel rows are high-contrast,
  rectilinear and repetitive. More capacity buys memorisation, not generalisation.
* **Negatives are in the corpus on purpose** — 17 of ``permian_modules_v1``'s 49
  training frames are bare desert with an all-zero mask. "Ground is not a panel"
  is the lesson the hotspot head never learned; BCE over those frames is where the
  segmenter learns it. ⚠️ **``block072_rows_v1`` contains ZERO bare-ground frames**,
  so training on it alone removes that lesson entirely — measured, not feared: a
  block-072-only arm painted panels onto **4 of 4** held-out bare-ground frames,
  up to 55% of the frame, while beating the July bar. That is the original
  desert-firing failure, and it is invisible to a val split with no negatives in
  it. **Train on both corpora.**

Loss: **Dice + BCE**. Not the focal-Tversky ``hotspot_train`` uses — that is tuned
for tiny, rare hotspot blobs (α=.7/β=.3 penalises false negatives hard, because a
missed hotspot is a missed defect). Panel rows are the opposite problem: large,
common, ~32% of a positive frame. Dice handles the region overlap; BCE keeps the
all-zero negative frames meaningful, which a pure-Dice loss would make degenerate
(Dice on an empty mask is undefined-ish and gradient-free).
"""

import logging
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import ConcatDataset, DataLoader, Dataset

logger = logging.getLogger(__name__)

CHECKPOINT_DIR = Path(__file__).resolve().parent / "checkpoints"

SEED = 42


class PermianModuleDataset(Dataset):
    """npz-per-tile panel-row dataset with orientation-invariance augmentation.

    Each archive holds ``image`` (float32 HxW, ALREADY per-frame normalised to
    [0,1] by the adapter — do NOT re-normalise here) and ``mask`` (uint8 HxW).
    """

    def __init__(self, root: str | os.PathLike, split: str = "train",
                 *, augment: bool = False) -> None:
        self.root = Path(root)
        self.split = split
        self.augment = augment
        split_dir = self.root / split
        if not split_dir.is_dir():
            raise FileNotFoundError(
                f"PermianModuleDataset: split dir not found: {split_dir}. Build the "
                "corpus with scripts/adapt_permian_modules_to_npz.py (needs the SD "
                "card — tiles are never committed)."
            )
        self._index: list[Path] = sorted(split_dir.glob("tile_*.npz"))
        if not self._index:
            raise FileNotFoundError(f"no tile_*.npz in {split_dir}")

    def __len__(self) -> int:
        return len(self._index)

    def __getitem__(self, idx: int):
        with np.load(self._index[idx]) as b:
            image = b["image"].astype("float32")
            mask = b["mask"].astype("float32")

        if self.augment:
            # Random SQUARE crop first. Frames are 512x640, so a 90-degree
            # rotation would transpose them to 640x512 and the batch could not
            # stack. Cropping to square makes the full dihedral group legal, and
            # buys translation augmentation for free — which a 49-tile corpus
            # badly needs. Cutting rows at the crop edge is a feature: it teaches
            # partial rows, which is exactly what frames at a block boundary look
            # like (several of ours are a single row clipped at the frame edge).
            side = min(image.shape)
            y0 = np.random.randint(0, image.shape[0] - side + 1)
            x0 = np.random.randint(0, image.shape[1] - side + 1)
            image = image[y0:y0 + side, x0:x0 + side]
            mask = mask[y0:y0 + side, x0:x0 + side]

            # Orientation invariance is the whole point: the corpus contains
            # horizontal rows (July) and diagonal rows (January) and nothing else.
            # k*90 rotations + flips give all 8 dihedral orientations, so "row" is
            # learned as a structure rather than as a direction.
            k = np.random.randint(4)
            if k:
                image = np.rot90(image, k)
                mask = np.rot90(mask, k)
            if np.random.rand() < 0.5:
                image, mask = np.fliplr(image), np.fliplr(mask)
            if np.random.rand() < 0.5:
                image, mask = np.flipud(image), np.flipud(mask)
            # Mild brightness/contrast jitter. The input is already per-frame
            # normalised, so this simulates a different scene contrast — NOT a
            # different absolute temperature, which the normalisation removed by
            # design (a January panel is colder than July ground; see ADR-0032).
            if np.random.rand() < 0.5:
                image = np.clip(image * np.random.uniform(0.85, 1.15)
                                + np.random.uniform(-0.05, 0.05), 0.0, 1.0)
            image, mask = np.ascontiguousarray(image), np.ascontiguousarray(mask)

        return (
            torch.from_numpy(image).unsqueeze(0),
            torch.from_numpy(mask).unsqueeze(0),
        )


def dice_bce_loss(logits: torch.Tensor, target: torch.Tensor,
                  *, bce_weight: float = 0.5, eps: float = 1e-6) -> torch.Tensor:
    """Dice + BCE for large, common regions.

    BCE is not decoration: 21 of 61 frames are all-zero negatives, and Dice alone
    gives them no usable gradient. Those frames are where "desert is not a panel"
    gets learned, which is the failure this whole arc exists to fix.
    """
    probs = torch.sigmoid(logits)
    num = 2.0 * (probs * target).sum(dim=(1, 2, 3)) + eps
    den = probs.sum(dim=(1, 2, 3)) + target.sum(dim=(1, 2, 3)) + eps
    dice = 1.0 - (num / den).mean()
    bce = F.binary_cross_entropy_with_logits(logits, target)
    return (1.0 - bce_weight) * dice + bce_weight * bce


@torch.no_grad()
def evaluate(model: nn.Module, loader: DataLoader, device: torch.device,
             *, threshold: float = 0.5) -> dict:
    """Pixel IoU / precision / recall over a split, plus negative-frame accuracy.

    ``negative_frame_fp_rate`` is reported separately and deliberately: the
    all-zero frames are the ones that matter most, and a model that quietly
    paints them would still post a respectable mean IoU because the positives
    dominate the average.
    """
    model.eval()
    inter = union = tp = fp = fn = 0.0
    neg_frames = neg_fp_frames = 0
    for x, y in loader:
        x, y = x.to(device), y.to(device)
        p = (torch.sigmoid(model(x)["mask_logits"]) > threshold).float()
        inter += (p * y).sum().item()
        union += ((p + y) > 0).float().sum().item()
        tp += (p * y).sum().item()
        fp += (p * (1 - y)).sum().item()
        fn += ((1 - p) * y).sum().item()
        for i in range(y.size(0)):
            if y[i].sum() == 0:
                neg_frames += 1
                if p[i].sum() > 0:
                    neg_fp_frames += 1
    return {
        "iou": inter / union if union else None,
        "precision": tp / (tp + fp) if (tp + fp) else None,
        "recall": tp / (tp + fn) if (tp + fn) else None,
        "negative_frames": neg_frames,
        "negative_frames_with_false_positives": neg_fp_frames,
    }


def build_train_dataset(roots: Sequence[str | os.PathLike]) -> Dataset:
    """Concatenate the ``train`` split of each corpus root.

    One dataset per root rather than one root holding everything: the corpora have
    different provenance, different labelling tools and different manifests, and
    keeping them physically separate is what lets an ablation ask "did the second
    corpus help?" instead of assuming it did.
    """
    parts = [PermianModuleDataset(r, "train", augment=True) for r in roots]
    for r, p in zip(roots, parts):
        logger.info("  corpus %s: %d train tiles", Path(r).name, len(p))
    return parts[0] if len(parts) == 1 else ConcatDataset(parts)


def train(cfg: dict) -> nn.Module:
    """Train ModuleSegmenter. Returns the trained model; the driver saves it.

    ``cfg["data_root"]`` may be one root or a list of roots. ``cfg["val_root"]``
    defaults to the FIRST training root — pass it explicitly when the held-out bar
    lives in a different corpus than the bulk of the training data.

    **Selection.** The returned weights are the LAST epoch, not the best-val epoch,
    when ``cfg["select"] == "last"`` (the default). That is deliberate: the val
    split here is also the arc's held-out bar, and picking the epoch that scores
    best on the bar is selecting on the test set — the same circularity that made
    the DJI Terra work worthless. Cosine annealing takes the LR to ~0, so the last
    epoch is a principled stopping point rather than an arbitrary one. The best-val
    state is still tracked and returned in ``cfg["_best_val_state"]`` for reference,
    clearly labelled as optimistic.
    """
    from ml.inference.solar.thermal.models.module_segmenter import ModuleSegmenter

    torch.manual_seed(SEED)
    np.random.seed(SEED)

    device = torch.device(cfg.get("device", "cuda" if torch.cuda.is_available() else "cpu"))
    epochs = int(cfg["epochs"])

    roots = cfg["data_root"]
    if isinstance(roots, (str, os.PathLike)):
        roots = [roots]
    roots = list(roots)
    val_root = cfg.get("val_root") or roots[0]

    train_ds = build_train_dataset(roots)
    val_ds = PermianModuleDataset(val_root, "val", augment=False)
    logger.info("train tiles=%d (%d corpora)  val tiles=%d from %s  device=%s",
                len(train_ds), len(roots), len(val_ds), Path(val_root).name, device)

    train_dl = DataLoader(train_ds, batch_size=int(cfg["batch_size"]), shuffle=True,
                          num_workers=0, drop_last=False)
    val_dl = DataLoader(val_ds, batch_size=int(cfg["batch_size"]), shuffle=False,
                        num_workers=0)

    model = ModuleSegmenter(base_channels=int(cfg.get("base_channels", 16))).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=float(cfg["lr"]),
                            weight_decay=float(cfg.get("weight_decay", 1e-4)))
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    use_amp = bool(cfg.get("mixed_precision", device.type == "cuda"))
    scaler = torch.amp.GradScaler(enabled=use_amp)

    best_iou, best_state, best_epoch = -1.0, None, 0
    history: list[dict] = []
    for ep in range(1, epochs + 1):
        model.train()
        tot = 0.0
        for x, y in train_dl:
            x, y = x.to(device), y.to(device)
            opt.zero_grad(set_to_none=True)
            with torch.amp.autocast(device_type=device.type, enabled=use_amp):
                loss = dice_bce_loss(model(x)["mask_logits"], y)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            tot += loss.item() * x.size(0)
        sched.step()
        m = evaluate(model, val_dl, device)
        iou = m["iou"] or 0.0
        history.append({"epoch": ep, "train_loss": tot / len(train_ds), **m})
        if iou > best_iou:
            best_iou, best_epoch = iou, ep
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        if ep % max(1, epochs // 10) == 0 or ep == 1 or ep == epochs:
            logger.info(
                "epoch %3d/%d  loss=%.4f  val_iou=%.4f  P=%.3f R=%.3f  neg_fp=%d/%d",
                ep, epochs, tot / len(train_ds), iou,
                m["precision"] or 0.0, m["recall"] or 0.0,
                m["negative_frames_with_false_positives"], m["negative_frames"],
            )

    # Hand both states back through cfg so the driver can save them side by side
    # and label them honestly. `select` decides which one the model CARRIES.
    cfg["_best_val_state"] = best_state
    cfg["_best_val_iou"] = best_iou
    cfg["_best_val_epoch"] = best_epoch
    cfg["_last_epoch_state"] = {k: v.detach().cpu().clone()
                                for k, v in model.state_dict().items()}
    cfg["_history"] = history

    select = cfg.get("select", "last")
    if select == "best_val":
        if best_state is not None:
            model.load_state_dict(best_state)
        logger.warning(
            "select=best_val: epoch %d was chosen BY the val split, so its val "
            "numbers are optimistic and are NOT a held-out result", best_epoch)
    logger.info("last-epoch val IoU %.4f; best-val IoU %.4f (epoch %d); serving the %s epoch",
                history[-1]["iou"] or 0.0, best_iou, best_epoch,
                "best-val" if select == "best_val" else "last")
    return model


__all__ = ["PermianModuleDataset", "build_train_dataset", "dice_bce_loss",
           "evaluate", "train", "CHECKPOINT_DIR"]
