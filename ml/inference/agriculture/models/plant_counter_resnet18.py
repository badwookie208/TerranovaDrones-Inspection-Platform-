from __future__ import annotations

"""
PlantCounterResNet18 — density-map regression with ImageNet-pretrained
ResNet-18 backbone.

Sibling to ``plant_counter.PlantCounter`` (the canonical 0.2.0-candidate
random-init density-map architecture). This variant swaps the random-init
CNN tower for a torchvision ResNet-18 trunk (~46 MB of ImageNet-1k
pretrained features) feeding a small upsampling decoder + density head.

Workstream context: 46th audit-doc follow-up. Final architectural
quick-win attempt after 5 prior failures (3 per-instance, 2 Bayesian).
If trained best-epoch count_mae < 1.130, this becomes the new canonical
at ``plant_counter-0.3.0-candidate``. Otherwise it joins the back burner.
"""

from pathlib import Path
from typing import Optional

import torch
import torch.nn as nn
import torch.nn.functional as F

# torchvision is pinned in requirements.txt (added 2026-05-25). Pretrained
# weights download once via curl --ssl-no-revoke to ~/.cache/torch/hub/
# checkpoints/ (same Windows-schannel workaround as GWHD).
import torchvision.models as tv_models


class PlantCounterResNet18(nn.Module):
    """RGB density-map regression with ImageNet-pretrained ResNet-18 trunk.

    Architecture
    ------------
    - **Trunk**: ResNet-18 layers 0-4 (conv1 + bn1 + relu + maxpool + layer1-4).
      Input 3×H×W; output 512×H/32×W/32. For 256×256 input → 512×8×8.
    - **Decoder**: five 2× upsample-conv-relu blocks taking 512×8×8
      progressively up to 64×256×256 (back to input resolution).
    - **Density head**: 1×1 conv → ReLU → 1-channel density map at input
      resolution.

    Backbone weights load lazily on first construction; cached at
    ``~/.cache/torch/hub/checkpoints/resnet18-f37072fd.pth`` (pre-fetched
    via curl per the 46th-follow-up workstream).
    """

    BACKBONE_WEIGHTS_URL = "https://download.pytorch.org/models/resnet18-f37072fd.pth"

    def __init__(self, in_channels: int = 3, *, pretrained_backbone: bool = True) -> None:
        super().__init__()
        self.in_channels = in_channels

        if in_channels != 3:
            raise ValueError(
                f"PlantCounterResNet18 requires in_channels=3 (ImageNet RGB convention); "
                f"got {in_channels}. Use the random-init PlantCounter for non-RGB."
            )

        if pretrained_backbone:
            weights = tv_models.ResNet18_Weights.IMAGENET1K_V1
        else:
            weights = None
        backbone = tv_models.resnet18(weights=weights)

        # Drop the classifier head; keep the conv trunk (in -> 512 features).
        self.trunk = nn.Sequential(
            backbone.conv1,
            backbone.bn1,
            backbone.relu,
            backbone.maxpool,
            backbone.layer1,  # 64 -> 64,  /4
            backbone.layer2,  # 64 -> 128, /8
            backbone.layer3,  # 128 -> 256, /16
            backbone.layer4,  # 256 -> 512, /32
        )

        # Decoder: 5 stages of 2x upsample + conv. From 512×8×8 (for 256×256 input)
        # back up to 64×256×256.
        # Channel reduction: 512 -> 256 -> 128 -> 64 -> 64 -> 64.
        def _up_block(in_c: int, out_c: int) -> nn.Sequential:
            return nn.Sequential(
                nn.Upsample(scale_factor=2.0, mode="bilinear", align_corners=False),
                nn.Conv2d(in_c, out_c, kernel_size=3, padding=1, bias=False),
                nn.BatchNorm2d(out_c),
                nn.ReLU(inplace=True),
            )

        self.up1 = _up_block(512, 256)  # /32 -> /16
        self.up2 = _up_block(256, 128)  # /16 -> /8
        self.up3 = _up_block(128, 64)   # /8  -> /4
        self.up4 = _up_block(64, 64)    # /4  -> /2
        self.up5 = _up_block(64, 64)    # /2  -> /1

        # Density head: 1x1 conv to 1 channel.
        self.density_head = nn.Conv2d(64, 1, kernel_size=1)

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        if x.ndim != 4:
            raise ValueError(
                f"PlantCounterResNet18.forward expected 4D (B,C,H,W), got {x.ndim}D"
            )
        if x.shape[1] != 3:
            raise ValueError(
                f"PlantCounterResNet18 requires 3-channel RGB input; got {x.shape[1]} channels"
            )

        feats = self.trunk(x)         # (B, 512, H/32, W/32)
        feats = self.up1(feats)       # (B, 256, H/16, W/16)
        feats = self.up2(feats)       # (B, 128, H/8,  W/8 )
        feats = self.up3(feats)       # (B, 64,  H/4,  W/4 )
        feats = self.up4(feats)       # (B, 64,  H/2,  W/2 )
        feats = self.up5(feats)       # (B, 64,  H,    W   )
        density = F.relu(self.density_head(feats), inplace=False)
        return {"density_map": density}

    @classmethod
    def from_pretrained(
        cls, weights_path: Optional[str] = None
    ) -> "PlantCounterResNet18":
        """Load a fine-tuned PlantCounterResNet18 checkpoint.

        Default path is ``ml/training/agriculture/checkpoints/plant_counter-0.3.0-candidate.pt``
        (the 46th-follow-up workstream's output). If that file doesn't exist
        (i.e. the workstream's training run wasn't promoted), this raises
        ``FileNotFoundError`` — meaning the random-init density-map
        ``PlantCounter`` at ``0.2.0-candidate`` is still operationally
        canonical and should be used via ``PlantCounter.from_pretrained()``.
        """
        if weights_path is None:
            repo_root = Path(__file__).resolve().parents[4]
            weights_path = (
                repo_root
                / "ml"
                / "training"
                / "agriculture"
                / "checkpoints"
                / "plant_counter-0.3.0-candidate.pt"
            )

        weights_path = Path(weights_path)
        if not weights_path.exists():
            raise FileNotFoundError(
                f"plant_counter-0.3.0-candidate checkpoint not found at {weights_path}. "
                "The ResNet-18 retry workstream did not produce a promoted "
                "candidate (best_count_mae did NOT beat the density-map baseline "
                "of 1.130). The canonical plant_counter remains the random-init "
                "0.2.0-candidate; use PlantCounter.from_pretrained() instead."
            )

        # Load with pretrained_backbone=False because we're loading the
        # full state from the checkpoint (which already includes the
        # fine-tuned trunk weights).
        model = cls(in_channels=3, pretrained_backbone=False)
        state = torch.load(weights_path, weights_only=True, map_location="cpu")
        model.load_state_dict(state["model_state_dict"])
        model.eval()
        return model


__all__ = ["PlantCounterResNet18"]
