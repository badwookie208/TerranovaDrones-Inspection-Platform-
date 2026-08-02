from __future__ import annotations

"""
Panel-row segmenter for solar PV thermal frames.

Role
----
**NOT a detection head.** This is the *upstream* component of the crop-to-module
architecture (``docs/scoping/crop-to-module-arc-2026-07-15.md``, Phase 0(b)): it
answers "where are the panels in this frame", returning a **binary mask**, not
``SolarDetection`` records. Module instances are recovered downstream by
subdividing each row along its long axis; the heads then classify per module.

It exists because the platform had no answer to that question at all, and the
consequence was measured: on the 2026-07-14 Permian flight, **100% of 24,462
detections landed on hot desert** (peak ≥ 51.2 °C against a scene p99 of 51.8) —
not one on a panel. HotspotUNet was trained on IRSAD single-module crops and fed
full frames of mostly-ground; it faithfully found the hottest thing present, which
is dirt. See ``docs/scoping/panel-segmentation-gap-2026-07-15.md``.

Why the input is normalised, not °C
-----------------------------------
``predict`` normalises **per frame** (p1–p99 → [0,1]), matching the training tiles
(ADR-0032). This is load-bearing, not hygiene: **a January panel is colder than
July ground** (scene means 22.4 vs 40.3 °C). An absolute-°C input teaches
"warm = panel", which is true in July and **inverts in January**. The mask must
come from *structure*.

The same trap has a second face, recorded here because it is the obvious "fix":
**do NOT threshold on temperature to find panels.** Panels are not the coldest
thing in frame — **the shadow under each tracker row is** (~28–32 °C vs the panels'
~40–45 °C). A cold-threshold mask selects the shadow *and* deletes the very
hotspots the pipeline exists to find.

Weights
-------
``from_pretrained`` loads ``module_segmenter-<semver>-<stage>.pt`` from
``ml/training/solar/thermal/checkpoints/``. It **raises** when the checkpoint is
absent — it never silently random-inits. An untrained ``nn.Module`` does random
inference, and a random mask upstream of every head would decide which pixels are
ever looked at while remaining invisible in the output (#409).
"""

import logging
from pathlib import Path
from typing import Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

logger = logging.getLogger(__name__)

#: Default checkpoint location, module-relative (house convention).
#: parents[5] is the REPO ROOT — parents[4] is `ml/`, which yields `ml/ml/...`.
#: Same index hotspot_unet.py:260 uses.
_CKPT_DIR = (
    Path(__file__).resolve().parents[5]
    / "ml" / "training" / "solar" / "thermal" / "checkpoints"
)
#: ⚠️ This and the `"segment"` row in `_version.py` MUST move together. If the file
#: says 0.2.0 and the registry says 0.1.0, every detection is stamped with a version
#: the served weights are not — and the publishability gate is reading a label rather
#: than a fact (the class of bug #409 was).
_DEFAULT_CKPT = "module_segmenter-0.2.0-candidate.pt"

#: Normalisation percentiles — must match scripts/adapt_permian_modules_to_npz.py.
#: If these drift apart, the model is served an input distribution it never saw.
NORM_PCTL = (1.0, 99.0)


# ---------------------------------------------------------------------------- #
# U-Net blocks                                                                  #
# ---------------------------------------------------------------------------- #
# Copy-pasted from hotspot_unet.py, deliberately. `_version.py:34-42` documents
# the policy: "the cost is six lines of duplication; the benefit is package-level
# isolation between domains." Do not refactor these into a shared module.


class _DoubleConv(nn.Module):
    """(Conv3x3 -> BN -> ReLU) x 2 — the workhorse encoder/decoder block."""

    def __init__(self, in_ch: int, out_ch: int) -> None:
        super().__init__()
        self.block = nn.Sequential(
            nn.Conv2d(in_ch, out_ch, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
            nn.Conv2d(out_ch, out_ch, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.block(x)


class _Down(nn.Module):
    """MaxPool downscale then _DoubleConv."""

    def __init__(self, in_ch: int, out_ch: int) -> None:
        super().__init__()
        self.op = nn.Sequential(nn.MaxPool2d(2), _DoubleConv(in_ch, out_ch))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.op(x)


class _Up(nn.Module):
    """Transpose-conv upsample, concat skip, then _DoubleConv."""

    def __init__(self, in_ch: int, skip_ch: int, out_ch: int) -> None:
        super().__init__()
        self.up = nn.ConvTranspose2d(in_ch, in_ch // 2, kernel_size=2, stride=2)
        self.conv = _DoubleConv(in_ch // 2 + skip_ch, out_ch)

    def forward(self, x: torch.Tensor, skip: torch.Tensor) -> torch.Tensor:
        x = self.up(x)
        diff_y = skip.size(2) - x.size(2)
        diff_x = skip.size(3) - x.size(3)
        x = F.pad(
            x, [diff_x // 2, diff_x - diff_x // 2, diff_y // 2, diff_y - diff_y // 2]
        )
        x = torch.cat([skip, x], dim=1)
        return self.conv(x)


# ---------------------------------------------------------------------------- #
# Model                                                                         #
# ---------------------------------------------------------------------------- #


class ModuleSegmenter(nn.Module):
    """4-stage U-Net segmenting **panel rows** in a solar thermal frame.

    ``base_channels=16`` (half of HotspotUNet's 32) on purpose: the corpus is
    **49 training frames**. Panel rows are high-contrast, rectilinear and
    repetitive — a small net is the appropriate capacity, and a large one would
    memorise 49 frames rather than learn "row".
    """

    def __init__(self, in_channels: int = 1, base_channels: int = 16) -> None:
        super().__init__()
        c = base_channels
        self.inc = _DoubleConv(in_channels, c)
        self.down1 = _Down(c, c * 2)
        self.down2 = _Down(c * 2, c * 4)
        self.down3 = _Down(c * 4, c * 8)
        self.down4 = _Down(c * 8, c * 16)
        self.up1 = _Up(c * 16, c * 8, c * 8)
        self.up2 = _Up(c * 8, c * 4, c * 4)
        self.up3 = _Up(c * 4, c * 2, c * 2)
        self.up4 = _Up(c * 2, c, c)
        self.mask_head = nn.Conv2d(c, 1, kernel_size=1)

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        """``(B, 1, H, W)`` -> ``{"mask_logits": (B, 1, H, W)}``."""
        if x.ndim != 4:
            raise ValueError(
                f"ModuleSegmenter.forward expected 4D (B,C,H,W), got {x.ndim}D"
            )
        e1 = self.inc(x)
        e2 = self.down1(e1)
        e3 = self.down2(e2)
        e4 = self.down3(e3)
        e5 = self.down4(e4)
        d = self.up1(e5, e4)
        d = self.up2(d, e3)
        d = self.up3(d, e2)
        d = self.up4(d, e1)
        return {"mask_logits": self.mask_head(d)}

    # ----- weights ---------------------------------------------------------- #

    @classmethod
    def from_pretrained(cls, weights_path: Optional[str] = None) -> "ModuleSegmenter":
        """Load trained weights. **Raises if absent — never random-inits.**

        A randomly-initialised segmenter would decide which pixels every head
        ever sees, and would do it invisibly: the frames it wrongly masked out
        produce no detections and therefore cannot appear in any count of what
        went wrong. See #409 for the same bug caught in PatternClassifier.
        """
        path = Path(weights_path) if weights_path else _CKPT_DIR / _DEFAULT_CKPT
        if not path.is_file():
            raise FileNotFoundError(
                f"ModuleSegmenter weights not found at {path}. Train via "
                "scripts/train_module_segmenter_permian.py (corpus: "
                "ml/training/solar/thermal/data/permian_modules_v1, rebuildable "
                "from the SD card via scripts/adapt_permian_modules_to_npz.py). "
                "This does NOT fall back to random init."
            )
        model = cls()
        state = torch.load(path, map_location="cpu", weights_only=True)
        model.load_state_dict(state["model_state_dict"])
        model.eval()
        return model

    # ----- inference adapter ------------------------------------------------ #

    @staticmethod
    def normalise(temp_array: np.ndarray) -> np.ndarray:
        """Per-frame p1–p99 -> [0,1]. MUST match the training adapter.

        Structure, not absolute temperature — see the module docstring.
        """
        d = np.asarray(temp_array, dtype=np.float32)
        lo = float(np.percentile(d, NORM_PCTL[0]))
        hi = float(np.percentile(d, NORM_PCTL[1]))
        if hi - lo < 1e-6:
            return np.zeros_like(d, dtype=np.float32)
        return np.clip((d - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)

    def segment(self, temp_array: np.ndarray, *, threshold: float = 0.6) -> np.ndarray:
        """°C frame -> boolean panel-row mask of the same shape.

        Returns a mask, **not detections**. This component emits no
        ``SolarDetection`` and is therefore invisible to the publishability gate
        unless its version is stamped into ``model_version`` via
        ``_combine_model_versions(segmenting=...)`` — see #405.

        ``threshold`` defaults to 0.6, not 0.5: a threshold sweep over the training
        corpus (2026-07-25) showed 0.6 keeps pixel precision 0.957 / recall 0.851
        (IoU 0.819) while cutting bare-ground boundary speckle ~30x vs 0.5 (257 px
        vs 7,722). The mask edge is the only place the -candidate segmenter is
        uncertain (a 1-2 px sliver along the row long-edge); tightening the decision
        there removes the ground-coupled edge sliver the module_crops depth-inset was
        added to compensate for — a config change, the model stays -candidate.
        """
        if temp_array.ndim != 2:
            raise ValueError(
                f"ModuleSegmenter.segment expected (H,W), got ndim={temp_array.ndim}"
            )
        h, w = temp_array.shape
        x = torch.from_numpy(self.normalise(temp_array)).float()[None, None]
        pad_h, pad_w = (16 - h % 16) % 16, (16 - w % 16) % 16
        if pad_h or pad_w:
            x = F.pad(x, (0, pad_w, 0, pad_h), mode="reflect")
        with torch.no_grad():
            logits = self.forward(x)["mask_logits"][0, 0].cpu().numpy()
        if pad_h or pad_w:
            logits = logits[:h, :w]
        return (1.0 / (1.0 + np.exp(-logits))) > threshold


__all__ = ["ModuleSegmenter", "NORM_PCTL"]
