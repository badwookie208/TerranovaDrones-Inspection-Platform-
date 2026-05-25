from __future__ import annotations

"""
OGI plume U-Net with a temporal-attention bottleneck.

Architecture summary
--------------------
- 4-stage U-Net encoder of plain (Conv-BN-ReLU)x2 blocks (hand-rolled; no
  torchvision dependency).
- Temporal attention block (``nn.MultiheadAttention`` over T) applied to the
  deepest encoder feature map. Lets the model exploit plume motion across the
  background-subtracted frame stack.
- 4-stage decoder with skip connections producing a per-pixel mask logit map and
  a per-pixel confidence scalar (sigmoid head, separate 1x1 conv).

Input shape conventions
-----------------------
``forward`` accepts either:

  - ``(B, T, 1, H, W)`` — full temporal stack (preferred).
  - ``(B, 1, H, W)``    — single MIP/composite frame (temporal-MIP shortcut).
                          Internally we expand to ``(B, 1, 1, H, W)``.

H and W must be multiples of 16 (four down-stages).

Outputs
-------
``forward`` returns a dict::

    {
        "mask_logits": Tensor of shape (B, 1, H, W),
        "confidence":  Tensor of shape (B, 1, H, W),  # sigmoid-activated
    }

Weights status
--------------
Untrained. ``from_pretrained`` raises ``NotImplementedError`` per scaffold rules.
See ``ml/cards/oil_gas/methane/ogi_plume_unet.md`` for the training/data plan.
"""

import logging
from dataclasses import asdict
from typing import Any, Optional, Union

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

# cv2 is used for contour extraction. It is heavy but is already a transitive
# dep of the geospatial stack, so we import it eagerly here.
import cv2  # type: ignore[import-untyped]

from ml.inference.oil_gas.methane._geo import _pixel_polygon_to_wgs84
from ml.inference.oil_gas.methane.record import MethaneDetection


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------- #
# Basic building blocks                                                         #
# ---------------------------------------------------------------------------- #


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
        # Pad if odd spatial sizes pushed shapes off by 1.
        diff_y = skip.size(2) - x.size(2)
        diff_x = skip.size(3) - x.size(3)
        x = F.pad(
            x,
            [diff_x // 2, diff_x - diff_x // 2, diff_y // 2, diff_y - diff_y // 2],
        )
        x = torch.cat([skip, x], dim=1)
        return self.conv(x)


class TemporalAttentionBlock(nn.Module):
    """
    Multi-head self-attention over the time axis at the U-Net bottleneck.

    Input  : (B, T, C, H, W)
    Output : (B, C, H, W)   — pooled over T after attention.

    Implementation note: we flatten the spatial dims into the batch dimension so
    that attention is computed per spatial location across time, which matches
    the "look at how this pixel evolves across the temporal window" prior that
    plume motion gives us. This is intentionally simple — a full
    spatio-temporal transformer is overkill for an early scaffold.
    """

    def __init__(self, channels: int, num_heads: int = 4) -> None:
        super().__init__()
        if channels % num_heads != 0:
            # Fall back to single-head if the channel count is awkward.
            num_heads = 1
        self.attn = nn.MultiheadAttention(
            embed_dim=channels, num_heads=num_heads, batch_first=True
        )
        self.norm = nn.LayerNorm(channels)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        b, t, c, h, w = x.shape
        # (B, T, C, H, W) -> (B*H*W, T, C)
        x_perm = x.permute(0, 3, 4, 1, 2).reshape(b * h * w, t, c)
        attn_out, _ = self.attn(x_perm, x_perm, x_perm)
        attn_out = self.norm(attn_out + x_perm)
        # Mean-pool over T, then reshape back.
        pooled = attn_out.mean(dim=1)  # (B*H*W, C)
        return pooled.reshape(b, h, w, c).permute(0, 3, 1, 2).contiguous()


# ---------------------------------------------------------------------------- #
# Main model                                                                    #
# ---------------------------------------------------------------------------- #


class OgiPlumeUNet(nn.Module):
    """Temporal-attention U-Net for OGI plume segmentation."""

    def __init__(
        self,
        in_channels: int = 1,
        base_channels: int = 32,
        temporal_frames: int = 8,
    ) -> None:
        super().__init__()
        self.in_channels = in_channels
        self.base_channels = base_channels
        self.temporal_frames = temporal_frames

        c1 = base_channels
        c2 = base_channels * 2
        c3 = base_channels * 4
        c4 = base_channels * 8
        c5 = base_channels * 16

        self.inc = _DoubleConv(in_channels, c1)
        self.down1 = _Down(c1, c2)
        self.down2 = _Down(c2, c3)
        self.down3 = _Down(c3, c4)
        self.down4 = _Down(c4, c5)

        self.temporal_attn = TemporalAttentionBlock(c5, num_heads=4)

        self.up1 = _Up(in_ch=c5, skip_ch=c4, out_ch=c4)
        self.up2 = _Up(in_ch=c4, skip_ch=c3, out_ch=c3)
        self.up3 = _Up(in_ch=c3, skip_ch=c2, out_ch=c2)
        self.up4 = _Up(in_ch=c2, skip_ch=c1, out_ch=c1)

        self.mask_head = nn.Conv2d(c1, 1, kernel_size=1)
        self.conf_head = nn.Conv2d(c1, 1, kernel_size=1)

    # ----- shape adapters --------------------------------------------------

    def _coerce_input(self, x: torch.Tensor) -> torch.Tensor:
        """Accept (B,T,1,H,W) or (B,1,H,W); return (B,T,C,H,W)."""
        if x.ndim == 4:
            # Temporal-MIP shortcut: pretend T=1.
            x = x.unsqueeze(1)
        if x.ndim != 5:
            raise ValueError(
                f"OgiPlumeUNet.forward expected 4D or 5D tensor, got {x.ndim}D"
            )
        return x

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        x = self._coerce_input(x)  # (B, T, C, H, W)
        b, t, c, h, w = x.shape

        # Encode each frame independently (weight-shared along T).
        x_flat = x.reshape(b * t, c, h, w)
        e1 = self.inc(x_flat)                # (BT, c1, H,  W)
        e2 = self.down1(e1)                  # (BT, c2, H/2,W/2)
        e3 = self.down2(e2)                  # (BT, c3, H/4,W/4)
        e4 = self.down3(e3)                  # (BT, c4, H/8,W/8)
        e5 = self.down4(e4)                  # (BT, c5, H/16,W/16)

        # Temporal attention at the bottleneck.
        _, c5, h5, w5 = e5.shape
        e5_t = e5.reshape(b, t, c5, h5, w5)
        bottleneck = self.temporal_attn(e5_t)  # (B, c5, h5, w5)

        # Decoder consumes the *centre-frame* skips. For temporal-MIP (T=1) this
        # is the only frame; for full stacks we pick t = T // 2.
        t_centre = t // 2
        def _centre(feat: torch.Tensor) -> torch.Tensor:
            f = feat.reshape(b, t, feat.size(1), feat.size(2), feat.size(3))
            return f[:, t_centre]

        d = self.up1(bottleneck, _centre(e4))
        d = self.up2(d, _centre(e3))
        d = self.up3(d, _centre(e2))
        d = self.up4(d, _centre(e1))

        mask_logits = self.mask_head(d)
        confidence = torch.sigmoid(self.conf_head(d))

        return {"mask_logits": mask_logits, "confidence": confidence}

    # ----- weights ---------------------------------------------------------

    @classmethod
    def from_pretrained(cls, weights_path: Optional[str] = None) -> "OgiPlumeUNet":
        """Load a trained ``OgiPlumeUNet`` checkpoint.

        Parameters
        ----------
        weights_path
            Path to a ``torch.save``d dict with a ``model_state_dict`` key.
            If ``None``, defaults to the synthetic-trained candidate at
            ``ml/training/oil_gas/methane/checkpoints/ogi_plume_unet-0.1.0-candidate.pt``.

        Returns
        -------
        OgiPlumeUNet
            Model in ``eval()`` mode with the checkpoint weights loaded.

        Raises
        ------
        FileNotFoundError
            If the resolved checkpoint path does not exist.

        Notes
        -----
        The current ``-candidate`` checkpoint was trained on synthetic OGI
        plume tiles (see ``ml/cards/oil_gas/methane/ogi_plume_unet.md``).
        It exists to demonstrate the training pipeline composes end-to-end
        and to give downstream callers a real ``from_pretrained`` to
        exercise; it is NOT production-ready. The temporal-attention block
        was exercised at T=1 (single-frame temporal-MIP shortcut) so its
        attention weights have not been meaningfully trained.
        """
        from pathlib import Path

        if weights_path is None:
            # __file__ = repo_root/ml/inference/oil_gas/methane/models/ogi_plume_unet.py
            # parents[5] walks: models -> methane -> oil_gas -> inference -> ml -> repo_root
            here = Path(__file__).resolve()
            repo_root = here.parents[5]
            weights_path = str(
                repo_root
                / "ml" / "training" / "oil_gas" / "methane"
                / "checkpoints" / "ogi_plume_unet-0.1.0-candidate.pt"
            )

        ckpt_path = Path(weights_path)
        if not ckpt_path.is_file():
            raise FileNotFoundError(
                f"OgiPlumeUNet.from_pretrained: checkpoint not found at {ckpt_path}. "
                "Run scripts/train_methane_ogi_synthetic.py to produce the "
                "candidate checkpoint, or pass a custom weights_path."
            )

        state = torch.load(ckpt_path, map_location="cpu", weights_only=True)
        if isinstance(state, dict) and "model_state_dict" in state:
            state = state["model_state_dict"]

        model = cls()
        model.load_state_dict(state)
        model.eval()
        logger.info(
            "OgiPlumeUNet.from_pretrained: loaded weights from %s", ckpt_path,
        )
        return model

    # ----- inference adapter ----------------------------------------------

    def predict(
        self,
        frame_or_stack: Union[np.ndarray, torch.Tensor],
        capture_pose: Any,
        extraction_provenance: dict,
        *,
        tenant_id: str,
        mission_id: str,
        site_id: str,
        model_version: str,
    ) -> list[MethaneDetection]:
        """
        Run a forward pass and convert the mask to a list of MethaneDetection.

        ``frame_or_stack`` may be either a ``(H, W)`` numpy array (single MIP
        frame) or ``(T, H, W)`` (temporal stack).

        ``tenant_id`` / ``mission_id`` / ``site_id`` / ``model_version`` are
        keyword-only and have no defaults: the orchestrator in ``detect.py``
        passes the authoritative values. Calling ``predict`` without them
        (e.g. from a notebook or stray test) raises ``TypeError`` at the
        boundary, which is the intended behaviour — there is no
        ``"PLACEHOLDER"`` fallback (working agreement #2).
        """
        self.eval()

        # Normalise to a 5D tensor.
        if isinstance(frame_or_stack, np.ndarray):
            arr = torch.from_numpy(frame_or_stack.astype(np.float32))
        else:
            arr = frame_or_stack.float()

        if arr.ndim == 2:                       # (H, W)
            arr = arr[None, None, None, ...]    # (1, 1, 1, H, W)
        elif arr.ndim == 3:                     # (T, H, W)
            arr = arr[None, :, None, ...]       # (1, T, 1, H, W)
        elif arr.ndim == 4:                     # (B, 1, H, W) — assume preset
            arr = arr.unsqueeze(1)
        elif arr.ndim != 5:
            raise ValueError(
                f"predict expected ndim in {{2,3,4,5}}, got {arr.ndim}"
            )

        with torch.no_grad():
            out = self.forward(arr)

        mask_logits = out["mask_logits"][0, 0].cpu().numpy()
        conf_map = out["confidence"][0, 0].cpu().numpy()

        # Threshold + find contours.
        bin_mask = (mask_logits > 0.0).astype(np.uint8)
        contours, _ = cv2.findContours(
            bin_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )

        detections: list[MethaneDetection] = []
        dropped_for_pose = 0
        h, w = bin_mask.shape
        for contour in contours:
            if len(contour) < 3:
                continue
            pixel_polygon = [(int(p[0][0]), int(p[0][1])) for p in contour]
            wgs84_polygon = _pixel_polygon_to_wgs84(
                capture_pose,
                pixel_polygon,
                image_hw=(h, w),
                sensor="ogi",
            )
            if wgs84_polygon is None:
                dropped_for_pose += 1
                continue

            # Confidence: mean of confidence map under the polygon.
            ys = np.array([p[1] for p in pixel_polygon])
            xs = np.array([p[0] for p in pixel_polygon])
            ys = np.clip(ys, 0, h - 1)
            xs = np.clip(xs, 0, w - 1)
            conf = float(np.clip(conf_map[ys, xs].mean(), 0.0, 1.0))

            detections.append(
                MethaneDetection(
                    tenant_id=tenant_id,
                    mission_id=mission_id,
                    site_id=site_id,
                    sensor_type="ogi",
                    geometry=wgs84_polygon,
                    confidence=conf,
                    model_version=model_version,
                    extraction_provenance=extraction_provenance,
                )
            )

        if dropped_for_pose:
            logger.warning(
                "OgiPlumeUNet.predict: dropped %d contour(s) due to "
                "missing/invalid capture_pose",
                dropped_for_pose,
            )

        return detections


__all__ = ["OgiPlumeUNet", "TemporalAttentionBlock"]
