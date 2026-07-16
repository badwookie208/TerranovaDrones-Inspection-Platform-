from __future__ import annotations

"""
Trainer for ``ModuleSegmenter`` — panel-row segmentation on Permian thermal frames.

In-package trainer, **no ``__main__``** — the driver
``scripts/train_module_segmenter_permian.py`` owns ``main()``. House convention;
mirrors ``hotspot_train.py``.

Corpus: ``ml/training/solar/thermal/data/permian_modules_v1`` (ADR-0032).
**49 train / 12 val.** That is small, and the design answers to it:

* **Augmentation is mandatory here, unlike ``hotspot_train``.** That trainer has
  none and doesn't need it — 4,002 IRSAD chips. We have 49 frames, and worse, the
  rows appear in exactly **two orientations**: horizontal (July) and diagonal
  (January). Without rotation the model memorises those two and calls it a day.
  The original U-Net trained on ~30 images with heavy augmentation; this is the
  same regime.
* **``base_channels=16``** (half of HotspotUNet). Panel rows are high-contrast,
  rectilinear and repetitive. More capacity buys memorisation, not generalisation.
* **Negatives are in the corpus on purpose** — 21 of 61 frames are bare desert
  with an all-zero mask. "Ground is not a panel" is the lesson the hotspot head
  never learned; BCE over those frames is where the segmenter learns it.

Loss: **Dice + BCE**. Not the focal-Tversky ``hotspot_train`` uses — that is tuned
for tiny, rare hotspot blobs (α=.7/β=.3 penalises false negatives hard, because a
missed hotspot is a missed defect). Panel rows are the opposite problem: large,
common, ~32% of a positive frame. Dice handles the region overlap; BCE keeps the
all-zero negative frames meaningful, which a pure-Dice loss would make degenerate
(Dice on an empty mask is undefined-ish and gradient-free).
"""

import logging
import os
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset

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


def train(cfg: dict) -> nn.Module:
    """Train ModuleSegmenter. Returns the trained model; the driver saves it."""
    from ml.inference.solar.thermal.models.module_segmenter import ModuleSegmenter

    torch.manual_seed(SEED)
    np.random.seed(SEED)

    device = torch.device(cfg.get("device", "cuda" if torch.cuda.is_available() else "cpu"))
    epochs = int(cfg["epochs"])

    train_ds = PermianModuleDataset(cfg["data_root"], "train", augment=True)
    val_ds = PermianModuleDataset(cfg["data_root"], "val", augment=False)
    logger.info("train tiles=%d  val tiles=%d  device=%s", len(train_ds), len(val_ds), device)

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

    best_iou, best_state = -1.0, None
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
        if iou > best_iou:
            best_iou = iou
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        if ep % max(1, epochs // 10) == 0 or ep == 1 or ep == epochs:
            logger.info(
                "epoch %3d/%d  loss=%.4f  val_iou=%.4f  P=%.3f R=%.3f  neg_fp=%d/%d",
                ep, epochs, tot / len(train_ds), iou,
                m["precision"] or 0.0, m["recall"] or 0.0,
                m["negative_frames_with_false_positives"], m["negative_frames"],
            )

    if best_state is not None:
        model.load_state_dict(best_state)   # best-val, not last-epoch
    logger.info("best val IoU: %.4f", best_iou)
    return model


__all__ = ["PermianModuleDataset", "dice_bce_loss", "evaluate", "train", "CHECKPOINT_DIR"]
