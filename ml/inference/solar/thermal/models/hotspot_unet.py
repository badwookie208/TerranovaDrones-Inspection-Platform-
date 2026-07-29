from __future__ import annotations

"""
Hotspot U-Net for solar PV thermal segmentation.

Architecture summary
--------------------
- 4-stage U-Net encoder of plain ``(Conv-BN-ReLU)x2`` blocks (hand-rolled; no
  torchvision dependency).
- No temporal block. Solar tiles are static — ortho tiles aggregate per-frame
  R-JPEGs at processing time, and even per-frame inspection captures one frame
  per panel position (no plume-style temporal evolution to model).
- 4-stage decoder with skip connections producing a per-pixel mask logit map
  and a per-pixel confidence scalar (sigmoid head, separate 1x1 conv).

Input shape conventions
-----------------------
``forward`` accepts ``(B, 1, H, W)`` — a single-channel mean-subtracted
temperature array. H and W must be multiples of 16 (four down-stages); the
``predict`` adapter handles the padding/coercion so callers can pass a
``(H, W)`` numpy ``float32`` array directly.

Outputs
-------
``forward`` returns a dict::

    {
        "mask_logits": Tensor of shape (B, 1, H, W),
        "confidence":  Tensor of shape (B, 1, H, W),  # sigmoid-activated
    }

Weights status
--------------
Untrained. ``from_pretrained`` raises ``NotImplementedError`` per scaffold
rules. See ``ml/cards/solar/thermal/hotspot_unet.md`` for the training plan,
dataset candidates (IRSAD-like benchmarks), and held-out-site protocol.

Detection contract
------------------
``predict`` emits ``SolarDetection`` records. Per cv-ml working agreements:

  - ``tenant_id`` / ``mission_id`` / ``site_id`` / ``model_version`` are
    required keyword-only arguments. No ``"PLACEHOLDER"`` fallback. Calling
    ``predict`` without them raises ``TypeError`` at the function boundary.
  - Records are constructed with these values authoritatively; no post-call
    re-stamping by the orchestrator.
  - Below ``HOTSPOT_DELTA_T_MIN_C`` the candidate is dropped as signal-noise.
    A candidate whose ΔT is NEGATIVE (colder than the surrounding panel) is
    always dropped: a hotspot must be hotter. See the note at the drop site.
  - IEC severity classification is NOT done here; that lives in
    ``tnv/classify.py``. We emit ``delta_t_c`` + ``pattern_hint`` only.
"""

import logging
from typing import Any, Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.inference.solar.thermal._geo import pixel_polygon_to_wgs84
from ml.inference.solar.thermal.config import (
    HOTSPOT_DELTA_T_MIN_C,
    HOTSPOT_MIN_PIXELS,
)
from ml.inference.solar.thermal.record import SolarDetection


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


# ---------------------------------------------------------------------------- #
# Main model                                                                    #
# ---------------------------------------------------------------------------- #


class HotspotUNet(nn.Module):
    """4-stage U-Net for solar PV hotspot segmentation on °C arrays."""

    def __init__(
        self,
        in_channels: int = 1,
        base_channels: int = 32,
        *,
        enable_aux_head: bool = False,
    ) -> None:
        """Initialise the HotspotUNet.

        Parameters
        ----------
        in_channels, base_channels
            As before — encoder input channels + base channel count.
        enable_aux_head
            If True, add an auxiliary 1×1 conv head producing
            ``aux_logits`` for the per-pixel "thermal heterogeneity, NOT
            defect" channel. Used by the class-aware mask synthesis
            workstream per ADR-0012 §Decision cv-ml Option 1c + the
            63rd/64th audit-doc follow-ups. Default False preserves the
            ``0.2.0-candidate`` loading contract (the existing checkpoint
            has no ``aux_head`` weights). When True, forward returns an
            extra ``aux_logits`` key in the output dict.
        """
        super().__init__()
        self.in_channels = in_channels
        self.base_channels = base_channels
        self.enable_aux_head = enable_aux_head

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

        self.up1 = _Up(in_ch=c5, skip_ch=c4, out_ch=c4)
        self.up2 = _Up(in_ch=c4, skip_ch=c3, out_ch=c3)
        self.up3 = _Up(in_ch=c3, skip_ch=c2, out_ch=c2)
        self.up4 = _Up(in_ch=c2, skip_ch=c1, out_ch=c1)

        self.mask_head = nn.Conv2d(c1, 1, kernel_size=1)
        self.conf_head = nn.Conv2d(c1, 1, kernel_size=1)
        # Heads are stored by key name in state_dict; aux_head is only
        # present when enable_aux_head=True. Eval/inference loaders that
        # need to support both architectures should sniff
        # `"aux_head.weight" in state_dict` before constructing.
        if enable_aux_head:
            self.aux_head = nn.Conv2d(c1, 1, kernel_size=1)

    # ----- preprocessing ----------------------------------------------------

    @staticmethod
    def normalise(temp_array: np.ndarray) -> np.ndarray:
        """°C array -> the model's input distribution. Robust z: median + MAD.

        **The single definition of this model's input transform.** ``predict``
        calls it and ``ml.training.solar.thermal.hotspot_train`` calls it, so a
        train/serve skew cannot be introduced by editing one of them.

        That is not hypothetical hygiene. Until 2026-07-16 the trainer applied
        ``image - image.mean()`` beneath a comment stating it did so *"so the
        input distribution matches the HotspotUNet.predict adapter's
        pre-normalisation step"* — while ``predict`` divided by a robust sigma the
        trainer never computed. The comment asserted the invariant; nothing
        enforced it; the two drifted for the life of the checkpoint. Measured
        per-module on IRSAD's held-out val, the gap was worth ~18 points of
        precision (57.1% served vs 38.8% as-trained), and every metric in the
        model card had been computed through the *trainer's* transform — i.e.
        described a pipeline production never ran.

        MAD (not stdev) because a hotspot is exactly the outlier a stdev would
        absorb into its own scale estimate: a bright defect inflates σ, shrinking
        the very z-score meant to reveal it. ``1.4826`` is the MAD→σ constant for
        a Gaussian. The ``1e-3`` floor keeps a dead-uniform tile from dividing by
        zero.
        """
        d = np.asarray(temp_array, dtype=np.float32)
        median = float(np.median(d))
        mad = float(np.median(np.abs(d - median)))
        robust_std = max(1.4826 * mad, 1e-3)
        return ((d - median) / robust_std).astype(np.float32)

    # ----- forward ----------------------------------------------------------

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        """Forward on ``(B, 1, H, W)`` -> ``{"mask_logits", "confidence"}``."""
        if x.ndim != 4:
            raise ValueError(
                f"HotspotUNet.forward expected 4D (B,C,H,W), got {x.ndim}D"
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

        mask_logits = self.mask_head(d)
        confidence = torch.sigmoid(self.conf_head(d))
        out = {"mask_logits": mask_logits, "confidence": confidence}
        if self.enable_aux_head:
            out["aux_logits"] = self.aux_head(d)
        return out

    # ----- weights ----------------------------------------------------------

    @classmethod
    def from_pretrained(
        cls, weights_path: Optional[str] = None
    ) -> "HotspotUNet":
        """Load a trained ``HotspotUNet`` checkpoint.

        Parameters
        ----------
        weights_path
            Path to a ``torch.save``d dict with a ``model_state_dict`` key,
            matching the shape produced by
            ``scripts/train_solar_hotspot_synthetic.py``. If ``None``, the
            module-local convention is used: the candidate checkpoint at
            ``ml/training/solar/thermal/checkpoints/hotspot_unet-0.1.0-candidate.pt``.

        Returns
        -------
        HotspotUNet
            Model in ``eval()`` mode with the checkpoint weights loaded.

        Raises
        ------
        FileNotFoundError
            If the resolved checkpoint path does not exist.

        Notes
        -----
        The current ``-candidate`` checkpoint was trained on synthetic data
        (see ``ml/cards/solar/thermal/hotspot_unet.md``). It exists to
        demonstrate the training pipeline composes end-to-end and to give
        downstream callers a real ``from_pretrained`` to exercise; it is
        NOT production-ready. Production deployment requires retraining on
        a real labeled dataset.
        """
        from pathlib import Path

        # Default candidate: 0.4.0, IRSAD-trained with the train/serve transform
        # fixed (2026-07-16). 0.4.0 replaces 0.2.0 as the served default: at
        # module level through predict() it is +24 pts recall at unchanged
        # precision (F1 65.4% vs 53.9%). 0.2.0 is retained on disk as lineage —
        # it is NOT reproducible from HEAD (the trainer's input transform
        # changed); pass weights_path explicitly to load it. The registry pin
        # (_version.py) and this default MUST agree. Keep in sync with
        # scripts/train_solar_hotspot_irsad.py and the model card.
        if weights_path is None:
            # repo_root / ml / training / solar / thermal / checkpoints / <name>
            here = Path(__file__).resolve()
            repo_root = here.parents[5]
            weights_path = str(
                repo_root
                / "ml" / "training" / "solar" / "thermal"
                / "checkpoints" / "hotspot_unet-0.4.0-candidate.pt"
            )

        ckpt_path = Path(weights_path)
        if not ckpt_path.is_file():
            raise FileNotFoundError(
                f"HotspotUNet.from_pretrained: checkpoint not found at {ckpt_path}. "
                "Run scripts/train_solar_hotspot_synthetic.py to produce the "
                "candidate checkpoint, or pass a custom weights_path."
            )

        state = torch.load(ckpt_path, map_location="cpu", weights_only=True)
        if isinstance(state, dict) and "model_state_dict" in state:
            state = state["model_state_dict"]

        model = cls()
        model.load_state_dict(state)
        model.eval()
        logger.info(
            "HotspotUNet.from_pretrained: loaded weights from %s", ckpt_path,
        )
        return model

    # ----- inference adapter ------------------------------------------------

    def predict(
        self,
        temp_array: np.ndarray,
        geotransform: Optional[tuple[float, ...]],
        crs: Optional[str],
        gsd_m_per_px: float,
        extraction_provenance: dict,
        *,
        tenant_id: str,
        mission_id: str,
        site_id: str,
        model_version: str,
        source_type: str = "validated_ortho",
        capture_pose: Any = None,
    ) -> list[SolarDetection]:
        """Run the U-Net on a °C temperature array and emit hotspot detections.

        Parameters
        ----------
        temp_array : np.ndarray
            ``(H, W)`` float32 array in degrees Celsius (the
            ``SolarThermalExtraction.data`` payload). NO IEC threshold is
            baked into the normalisation step.
        geotransform, crs : optional
            For ``"validated_ortho"`` extractions; used by
            ``pixel_polygon_to_wgs84`` for real projection. ``None`` /
            ``None`` for ``"rjpeg_frame"``.
        gsd_m_per_px : float
            Ground sample distance, used to (a) size the single-cell-vs-cluster
            pattern hint heuristic, (b) feed the rjpeg flat-earth fallback.
        capture_pose :
            ``SolarCapturePose`` for the rjpeg path (``None`` for orthos).
        tenant_id / mission_id / site_id / model_version :
            Required keyword-only. Stamped onto every emitted record. There
            is no ``"PLACEHOLDER"`` default — calling ``predict`` without
            these raises ``TypeError`` at the boundary (working agreement #2).

        Returns
        -------
        list[SolarDetection]
            One per connected component above ``HOTSPOT_MIN_PIXELS`` whose
            ``ΔT`` is at least ``HOTSPOT_DELTA_T_MIN_C`` — **signed**, so a
            component colder than the surrounding panel is never returned.
            Records carry
            ``pattern_hint="single_cell"`` for sub-cell-footprint components
            and ``"hotspot_cluster"`` otherwise; the pattern classifier
            refines this in a second stage.
        """
        self.eval()

        if temp_array.ndim != 2:
            raise ValueError(
                f"HotspotUNet.predict expected (H,W) array, got ndim="
                f"{temp_array.ndim}"
            )

        temp_array = np.asarray(temp_array, dtype=np.float32)
        h, w = temp_array.shape

        # ------------------------------------------------------------------ #
        # 1. Pre-normalize: robust z via median + MAD. NO IEC threshold here. #
        # ------------------------------------------------------------------ #
        # Delegated to HotspotUNet.normalise so the trainer applies the exact
        # same transform by construction rather than by comment. `median` is
        # still needed below as the global ΔT fallback.
        median = float(np.median(temp_array))
        normed = self.normalise(temp_array)

        # 2. Forward pass.
        x = torch.from_numpy(normed).float()[None, None, ...]  # (1, 1, H, W)
        # Pad to multiple of 16 for the 4-down U-Net.
        pad_h = (16 - h % 16) % 16
        pad_w = (16 - w % 16) % 16
        if pad_h or pad_w:
            x = F.pad(x, (0, pad_w, 0, pad_h), mode="reflect")

        with torch.no_grad():
            out = self.forward(x)

        mask_logits = out["mask_logits"][0, 0].cpu().numpy()
        conf_map = out["confidence"][0, 0].cpu().numpy()
        # Crop padding back off.
        if pad_h or pad_w:
            mask_logits = mask_logits[:h, :w]
            conf_map = conf_map[:h, :w]

        # 3. Threshold in sigmoid space + morphological clean.
        # Lazy imports — skimage is heavy and only needed at predict time.
        try:
            from skimage.measure import find_contours, label, regionprops
            from skimage.morphology import binary_closing, binary_opening, disk
        except ImportError as exc:  # pragma: no cover - dep gate
            raise ImportError(
                "scikit-image is required for HotspotUNet.predict; install "
                "scikit-image to use the inference adapter"
            ) from exc

        bin_mask = 1.0 / (1.0 + np.exp(-mask_logits)) > 0.5
        bin_mask = binary_opening(bin_mask, disk(1))
        bin_mask = binary_closing(bin_mask, disk(2))

        # 4. Connected components and per-component records.
        labelled = label(bin_mask.astype(np.uint8), connectivity=2)
        regions = regionprops(labelled)

        detections: list[SolarDetection] = []
        dropped_geometry = 0
        dropped_signal_noise = 0
        dropped_cold = 0
        for region in regions:
            if region.area < HOTSPOT_MIN_PIXELS:
                continue

            # Contour for the polygon. find_contours returns (row, col) — we
            # convert to (col, row) = (x, y) pixel coords for the projector.
            sub_mask = labelled == region.label
            contours = find_contours(sub_mask.astype(np.float32), 0.5)
            if not contours:
                continue
            # Take the longest contour as the outer boundary.
            best_contour = max(contours, key=len)
            polygon_px = [(float(c), float(r)) for r, c in best_contour]

            # 4a. ΔT vs local panel baseline using a dilated ring as
            # "surrounding panel". If the dilation hits the image edge we
            # fall back to the global median (computed once above).
            min_r, min_c, max_r, max_c = region.bbox
            half_h = max_r - min_r
            half_w = max_c - min_c
            pad_r = int(round(0.5 * half_h))
            pad_c = int(round(0.5 * half_w))
            r0 = min_r - pad_r
            r1 = max_r + pad_r
            c0 = min_c - pad_c
            c1 = max_c + pad_c

            peak_temp = float(temp_array[sub_mask].max())
            if r0 < 0 or c0 < 0 or r1 > h or c1 > w:
                baseline_temp = median  # global fallback
            else:
                window = temp_array[r0:r1, c0:c1]
                ring_mask = np.ones_like(window, dtype=bool)
                # Carve out the inner hotspot region from the ring.
                inner_r0 = min_r - r0
                inner_r1 = max_r - r0
                inner_c0 = min_c - c0
                inner_c1 = max_c - c0
                ring_mask[inner_r0:inner_r1, inner_c0:inner_c1] = False
                ring_values = window[ring_mask]
                baseline_temp = (
                    float(np.median(ring_values))
                    if ring_values.size > 0
                    else median
                )

            delta_t_c = peak_temp - baseline_temp
            if delta_t_c < HOTSPOT_DELTA_T_MIN_C:
                # A hotspot must be HOTTER than the panel around it. This
                # previously tested abs(delta_t_c), on the reasoning that any
                # strong thermal contrast is signal rather than noise — but the
                # record still went out tagged `single_cell` / `hotspot_cluster`
                # and `tnv/classify.py` then applied IEC *hot*-anomaly severity
                # to it. Measured on the 2026-07-29 Permian block-85 flight:
                # 790 of 4,127 emitted detections had NEGATIVE ΔT, the most
                # extreme -23.6 °C — regions 23 °C COLDER than their
                # surroundings, reported as hotspots.
                #
                # Cold anomalies are not in this head's scope (no cold class
                # exists in the `pattern_hint` vocabulary, and IEC TS 62446-3
                # severity is defined for hot anomalies), so they are dropped —
                # but counted and logged separately from ordinary noise, because
                # "we found strongly cold regions and discarded them" is
                # information, not nothing.
                if delta_t_c <= -HOTSPOT_DELTA_T_MIN_C:
                    dropped_cold += 1
                else:
                    dropped_signal_noise += 1
                continue

            # 4b. Project polygon to WGS84.
            wgs84_polygon = pixel_polygon_to_wgs84(
                polygon_px,
                geotransform,
                crs,
                capture_pose=capture_pose,
                image_hw=(h, w),
                gsd_m_per_px=gsd_m_per_px,
            )
            if wgs84_polygon is None:
                dropped_geometry += 1
                continue

            # 4c. Pattern hint heuristic.
            #
            # We approximate "≤ 0.5 m² in WGS84 metres" via pixel area times
            # GSD² so we do not have to round-trip through the polygon area
            # in spherical metres (cheap-and-correct for nadir imagery).
            area_m2 = float(region.area) * (gsd_m_per_px ** 2)
            if area_m2 <= 0.5:
                hint = "single_cell"
            else:
                hint = "hotspot_cluster"

            # 4d. Confidence: mean of confidence map under the polygon.
            try:
                conf = float(np.clip(conf_map[sub_mask].mean(), 0.0, 1.0))
            except Exception:  # pragma: no cover - defensive
                conf = 0.0

            detections.append(
                SolarDetection(
                    tenant_id=tenant_id,
                    mission_id=mission_id,
                    site_id=site_id,
                    source_type=source_type,
                    geometry=wgs84_polygon,
                    delta_t_c=float(delta_t_c),
                    peak_temp_c=float(peak_temp),
                    baseline_temp_c=float(baseline_temp),
                    confidence=conf,
                    pattern_hint=hint,
                    model_version=model_version,
                    head_key="hotspot",
                    extraction_provenance=extraction_provenance,
                )
            )

        if dropped_geometry:
            logger.warning(
                "HotspotUNet.predict: dropped %d component(s) due to "
                "projection failure (no geotransform/crs and no pose)",
                dropped_geometry,
            )
        if dropped_signal_noise:
            logger.info(
                "HotspotUNet.predict: dropped %d component(s) below "
                "HOTSPOT_DELTA_T_MIN_C=%.2f °C signal-noise floor",
                dropped_signal_noise,
                HOTSPOT_DELTA_T_MIN_C,
            )
        if dropped_cold:
            # WARNING, not info: a strongly COLD region is a real thermal
            # feature this head cannot classify, so the operator should know it
            # was seen and discarded rather than assume the frame was clean.
            logger.warning(
                "HotspotUNet.predict: dropped %d component(s) that were at "
                "least %.2f °C COLDER than the surrounding panel — a hotspot "
                "head cannot classify a cold anomaly, so these are discarded "
                "rather than reported as hotspots",
                dropped_cold,
                HOTSPOT_DELTA_T_MIN_C,
            )

        return detections


__all__ = ["HotspotUNet"]
