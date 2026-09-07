from __future__ import annotations

"""
Substation component classifier.

What it does
------------
Segments + classifies primary substation hardware components from a single
extraction's pixel array (thermal °C array, RGB image, or — though not
typical — a UV photon map). The supported component classes mirror
``SubstationDetection.component_class``:

  ``bushing``, ``ct_pt``, ``breaker``, ``disconnect_switch``,
  ``transformer_radiator``, ``transformer_tank``, ``insulator``,
  ``conductor``, ``arrester``, ``unknown``.

How it works (scaffold)
-----------------------
The architecture is a small ResNet-style multiclass classifier head over
crops, fronted by a stubbed segmentation step. The scaffold does NOT have
trained weights; ``from_pretrained`` raises ``NotImplementedError`` and
the predict path returns an empty list at module load. The contour /
projection / record-construction wiring is wired through so callers can
exercise the pipeline end-to-end as soon as weights land.

For the downstream contract, the salient bit is the per-class ->
``component_material`` mapping (``_DEFAULT_MATERIAL_BY_CLASS``). The
thermal-anomaly head reads ``component_material`` off the emitted
``SubstationDetection`` records to drive the two-pass ε correction
against the ``SUBSTATION_EMISSIVITY`` table. The mapping below uses the
most conservative reasonable default per class; a more sophisticated
material classifier (porcelain vs polymer disambiguation, painted vs
galvanized steel) is stubbed for the candidate stage.

What the thermal head reads off this record
-------------------------------------------
- ``geometry``           — polygon defining the component footprint in WGS84.
- ``component_class``    — the head's verdict on what the component is.
- ``component_material`` — the material assumed for ε lookup.

All thermal numeric fields (``peak_temp_c``, ``delta_t_*``,
``discharge_intensity``, ``vegetation_height_estimate_m``,
``severity_tier``) are ``None`` on a component_classifier record — they
are populated by the dedicated heads.
"""

import logging
from typing import Any, Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.inference.substation._geo import pixel_polygon_to_wgs84
from ml.inference.substation.record import SubstationDetection


logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Component class -> default material (used for two-pass ε lookup)             #
# --------------------------------------------------------------------------- #
# The keys MUST be members of ``SubstationDetection.component_class`` (closed
# set in record.py). The values MUST be keys of
# ``thermography.extract.substation.emissivity.SUBSTATION_EMISSIVITY``.
# When the mapping is updated, the thermal_anomaly head's per-material gate
# (``UNRELIABLE_MATERIALS`` test) is automatically picked up.
#
# Conservative defaults — bias toward porcelain / painted finishes (high ε,
# trustworthy radiometric inversion). Polymer / metallic disambiguation is
# left to a candidate-stage material classifier.
_DEFAULT_MATERIAL_BY_CLASS: dict[str, str] = {
    "bushing":              "porcelain_bushing",
    "ct_pt":                "ct_pt_housing",
    "breaker":              "circuit_breaker_porcelain",
    "disconnect_switch":    "disconnect_switch_hardware",
    "transformer_radiator": "transformer_radiator",
    "transformer_tank":     "transformer_tank_painted",
    "insulator":            "porcelain_insulator",
    "conductor":            "copper_oxidized",
    "arrester":             "porcelain_insulator",   # most arresters: porcelain housing
    "unknown":              "painted_steel",         # conservative neutral
}


# --------------------------------------------------------------------------- #
# Architecture                                                                  #
# --------------------------------------------------------------------------- #


class _ResidualBlock(nn.Module):
    """Plain (Conv-BN-ReLU)x2 with a 1x1 residual projection.

    Hand-rolled — no torchvision dependency, identical pattern to the solar
    heads.
    """

    def __init__(self, in_ch: int, out_ch: int, stride: int = 1) -> None:
        super().__init__()
        self.conv1 = nn.Conv2d(in_ch, out_ch, 3, stride=stride, padding=1, bias=False)
        self.bn1 = nn.BatchNorm2d(out_ch)
        self.conv2 = nn.Conv2d(out_ch, out_ch, 3, stride=1, padding=1, bias=False)
        self.bn2 = nn.BatchNorm2d(out_ch)
        if stride != 1 or in_ch != out_ch:
            self.shortcut: nn.Module = nn.Sequential(
                nn.Conv2d(in_ch, out_ch, 1, stride=stride, bias=False),
                nn.BatchNorm2d(out_ch),
            )
        else:
            self.shortcut = nn.Identity()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y = F.relu(self.bn1(self.conv1(x)), inplace=True)
        y = self.bn2(self.conv2(y))
        return F.relu(y + self.shortcut(x), inplace=True)


class ComponentClassifier(nn.Module):
    """Small ResNet-style multiclass component classifier.

    Accepts ``(B, C, H, W)`` tensors. ``C`` is 1 for thermal °C arrays, 3
    for RGB. The architecture treats the input channel count as
    configurable so the same module can be reused across modalities; in
    practice we instantiate it once per modality.

    The output head is 10-way matching the closed set in
    ``SubstationDetection.component_class``:

        ["bushing", "ct_pt", "breaker", "disconnect_switch",
         "transformer_radiator", "transformer_tank", "insulator",
         "conductor", "arrester", "unknown"]
    """

    CLASS_NAMES: tuple[str, ...] = (
        "bushing",
        "ct_pt",
        "breaker",
        "disconnect_switch",
        "transformer_radiator",
        "transformer_tank",
        "insulator",
        "conductor",
        "arrester",
        "unknown",
    )

    def __init__(
        self,
        in_channels: int = 1,
        base_channels: int = 32,
        num_classes: int = 10,
    ) -> None:
        super().__init__()
        if num_classes != len(self.CLASS_NAMES):
            raise ValueError(
                f"num_classes={num_classes} must match len(CLASS_NAMES)="
                f"{len(self.CLASS_NAMES)}"
            )
        self.in_channels = in_channels
        c1 = base_channels
        c2 = base_channels * 2
        c3 = base_channels * 4
        c4 = base_channels * 8

        self.stem = nn.Sequential(
            nn.Conv2d(in_channels, c1, kernel_size=5, stride=2, padding=2, bias=False),
            nn.BatchNorm2d(c1),
            nn.ReLU(inplace=True),
        )
        self.block1 = _ResidualBlock(c1, c2, stride=2)
        self.block2 = _ResidualBlock(c2, c3, stride=2)
        self.block3 = _ResidualBlock(c3, c4, stride=2)

        # Stubbed segmentation head — 1x1 conv at the c2 feature level that
        # produces a coarse component-vs-background mask. Real architecture
        # will fold in a small U-Net decoder in the candidate stage.
        self.seg_head = nn.Conv2d(c2, 1, kernel_size=1)

        self.pool = nn.AdaptiveAvgPool2d(1)
        self.classifier = nn.Linear(c4, num_classes)

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        if x.ndim != 4:
            raise ValueError(
                f"ComponentClassifier.forward expected 4D (B,C,H,W), "
                f"got {x.ndim}D"
            )
        s = self.stem(x)
        b1 = self.block1(s)
        seg_logits = self.seg_head(b1)
        b2 = self.block2(b1)
        b3 = self.block3(b2)
        pooled = self.pool(b3).flatten(1)
        class_logits = self.classifier(pooled)
        return {"seg_logits": seg_logits, "class_logits": class_logits}

    @classmethod
    def from_pretrained(
        cls, weights_path: Optional[str] = None
    ) -> "ComponentClassifier":
        """Load a trained ``ComponentClassifier`` checkpoint.

        Parameters
        ----------
        weights_path
            Path to a ``torch.save``d dict with a ``model_state_dict`` key.
            If ``None``, defaults to the HuggingFace-AndrzejDD-trained
            candidate at
            ``ml/training/substation/checkpoints/component/component_classifier-0.2.0-candidate.pt``
            (promoted 2026-05-25 per ADR-0007).

        Returns
        -------
        ComponentClassifier
            Model in ``eval()`` mode with the checkpoint weights loaded.

        Raises
        ------
        FileNotFoundError
            If the resolved checkpoint path does not exist.

        Notes
        -----
        The current ``0.2.0-candidate`` checkpoint was trained on
        HuggingFace ``AndrzejDD/15-class-Substation-Equipment`` (Apache-2.0)
        per ADR-0007 — 144,709 single-channel luminance crops mapped onto
        the platform's 10-class taxonomy. Best-epoch val_top1 = 0.9768;
        balanced accuracy over the 6 covered platform classes = 0.9597.
        Three platform classes (``bushing``, ``transformer_radiator``,
        ``conductor``) have ZERO source-class coverage in this corpus and
        the head is at-or-near-random on those classes. See
        ``ml/cards/substation/component_classifier.md`` for the full
        honest-scope caveats. Stays at ``-candidate`` per the cv-ml
        held-out-customer-SITE rule; ``-shadow`` advancement requires
        per-tenant Candidate 3 data or the IEEE PES Substation benchmark.
        """
        from pathlib import Path

        if weights_path is None:
            # __file__ = repo_root/ml/inference/substation/models/component_classifier.py
            # parents[4] walks: models -> substation -> inference -> ml -> repo_root
            here = Path(__file__).resolve()
            repo_root = here.parents[4]
            weights_path = str(
                repo_root
                / "ml" / "training" / "substation"
                / "checkpoints" / "component"
                / "component_classifier-0.2.0-candidate.pt"
            )

        ckpt_path = Path(weights_path)
        if not ckpt_path.is_file():
            raise FileNotFoundError(
                f"ComponentClassifier.from_pretrained: checkpoint not found at {ckpt_path}. "
                "Run scripts/train_substation_component_huggingface_andrzejdd.py to produce "
                "the 0.2.0-candidate checkpoint, or pass a custom weights_path."
            )

        state = torch.load(ckpt_path, map_location="cpu", weights_only=True)
        if isinstance(state, dict) and "model_state_dict" in state:
            state = state["model_state_dict"]

        model = cls()
        model.load_state_dict(state)
        model.eval()
        logger.info(
            "ComponentClassifier.from_pretrained: loaded weights from %s", ckpt_path,
        )
        return model

    # ------------------------------------------------------------------ #
    # Inference adapter                                                   #
    # ------------------------------------------------------------------ #

    def predict(
        self,
        data: np.ndarray,
        capture_pose: Any,
        extraction_provenance: dict,
        *,
        tenant_id: str,
        mission_id: str,
        site_id: str,
        model_version: str,
        nerc_cip_classification: str,
        bay_id: str,
        bay_name: Optional[str],
        voltage_level_kv: float,
        modality: str = "thermal_radiometric",
    ) -> list[SubstationDetection]:
        """Run segmentation + classification and emit per-component records.

        The scaffold uses a simple tile-and-classify strategy:

          1. Forward pass produces a coarse segmentation map plus a single
             classifier head over the global crop. In the candidate stage
             this is replaced with per-component crop classification.
          2. Threshold the segmentation map at sigmoid >= 0.5; clean with
             morphology; connected-component label.
          3. For each connected component above the area floor, derive a
             contour, project to WGS84 via ``_geo.pixel_polygon_to_wgs84``,
             assign a component class (scaffold: the global classifier's
             argmax), and look up the conservative default
             ``component_material``.
          4. Emit a ``SubstationDetection`` with ``head_key="component"``;
             ALL thermal / UV / vegetation numeric fields are ``None``.

        Required keyword-only arguments
        -------------------------------
        tenant_id, mission_id, site_id, model_version, nerc_cip_classification,
        bay_id, bay_name, voltage_level_kv

        These are stamped authoritatively onto every emitted record. There
        is NO ``"PLACEHOLDER"`` default — calling ``predict`` without them
        raises ``TypeError`` at the function boundary (working agreement
        #2; carry-over from solar M5 lesson).
        """
        self.eval()

        data = np.asarray(data)
        if data.ndim == 2:
            h, w = data.shape
            chw = data[None, None, ...].astype(np.float32)
        elif data.ndim == 3:
            # (H, W, C) for visual RGB.
            h, w, _ = data.shape
            chw = np.transpose(data.astype(np.float32), (2, 0, 1))[None, ...]
        else:
            raise ValueError(
                f"ComponentClassifier.predict expected (H,W) or (H,W,3) "
                f"array, got ndim={data.ndim}"
            )

        # Coarse normalisation. Thermal °C arrays already have a sensible
        # scale; for RGB we map [0, 255] -> [0, 1]. NO IEC / NETA threshold
        # is baked into normalisation.
        if chw.shape[1] == 3 and chw.max() > 1.5:
            chw = chw / 255.0
        else:
            # Robust z for the thermal modality.
            median = float(np.median(chw))
            mad = float(np.median(np.abs(chw - median)))
            robust_std = max(1.4826 * mad, 1e-3)
            chw = (chw - median) / robust_std

        x = torch.from_numpy(chw).float()
        # Pad to multiple of 8 for the 3-stride architecture.
        pad_h = (8 - h % 8) % 8
        pad_w = (8 - w % 8) % 8
        if pad_h or pad_w:
            x = F.pad(x, (0, pad_w, 0, pad_h), mode="reflect")

        with torch.no_grad():
            out = self.forward(x)

        seg_logits = out["seg_logits"][0, 0].cpu().numpy()
        class_logits = out["class_logits"][0].cpu().numpy()

        # Upsample seg map to original (H, W).
        try:
            from skimage.transform import resize
        except ImportError as exc:  # pragma: no cover - dep gate
            raise ImportError(
                "scikit-image is required for ComponentClassifier.predict; "
                "install scikit-image to use the inference adapter"
            ) from exc
        seg_full = resize(
            seg_logits,
            (h + pad_h, w + pad_w),
            order=1,
            preserve_range=True,
            anti_aliasing=False,
        )
        seg_full = seg_full[:h, :w]

        # Threshold + clean + connected components.
        try:
            from skimage.measure import find_contours, label, regionprops
            from skimage.morphology import binary_closing, binary_opening, disk
        except ImportError as exc:  # pragma: no cover - dep gate
            raise ImportError(
                "scikit-image is required for ComponentClassifier.predict; "
                "install scikit-image to use the inference adapter"
            ) from exc

        prob = 1.0 / (1.0 + np.exp(-seg_full))
        bin_mask = prob > 0.5
        bin_mask = binary_opening(bin_mask, disk(1))
        bin_mask = binary_closing(bin_mask, disk(2))

        labelled = label(bin_mask.astype(np.uint8), connectivity=2)
        regions = regionprops(labelled)

        class_idx = int(np.argmax(class_logits))
        component_class = self.CLASS_NAMES[class_idx]
        component_material = _DEFAULT_MATERIAL_BY_CLASS.get(component_class)

        # Softmax over class logits for a calibrated-ish confidence in [0,1].
        e = np.exp(class_logits - class_logits.max())
        probs = e / e.sum() if e.sum() > 0 else np.zeros_like(e)
        confidence = float(probs[class_idx])

        detections: list[SubstationDetection] = []
        dropped_geometry = 0
        min_area_px = 16  # background tile is the global crop; floor is liberal

        for region in regions:
            if region.area < min_area_px:
                continue

            sub_mask = labelled == region.label
            contours = find_contours(sub_mask.astype(np.float32), 0.5)
            if not contours:
                continue
            best_contour = max(contours, key=len)
            polygon_px = [(float(c), float(r)) for r, c in best_contour]

            wgs84_polygon = pixel_polygon_to_wgs84(
                polygon_px,
                geotransform=None,
                crs=None,
                pose=capture_pose,
                image_hw=(h, w),
                # The scale comes from the recorded standoff, carried on the
                # pose. Absent it the projector refuses rather than deriving
                # one from the altitude field -- which produced positions ~20x
                # out, silently.
                gsd_m_per_px=getattr(capture_pose, "gsd_m_per_px", None),
            )
            if wgs84_polygon is None:
                dropped_geometry += 1
                continue

            detections.append(
                SubstationDetection(
                    tenant_id=tenant_id,
                    mission_id=mission_id,
                    site_id=site_id,
                    modality=modality,
                    bay_id=bay_id,
                    bay_name=bay_name,
                    voltage_level_kv=float(voltage_level_kv),
                    component_class=component_class,
                    component_material=component_material,
                    geometry=wgs84_polygon,
                    confidence=confidence,
                    nerc_cip_classification=nerc_cip_classification,
                    model_version=model_version,
                    head_key="component",
                    extraction_provenance=extraction_provenance,
                )
            )

        if dropped_geometry:
            logger.warning(
                "ComponentClassifier.predict: dropped %d region(s) due to "
                "projection failure (no geotransform/crs and no pose)",
                dropped_geometry,
            )

        return detections


__all__ = ["ComponentClassifier"]
