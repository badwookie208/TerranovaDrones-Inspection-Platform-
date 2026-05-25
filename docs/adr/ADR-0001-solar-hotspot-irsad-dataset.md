# ADR-0001: Adopt IRSAD as the first real-data training source for `HotspotUNet`

- **Status**: Accepted
- **Date**: 2026-05-22
- **Domain**: Solar PV thermal — `ml/inference/solar/thermal/`
- **Decision-makers**: Platform owner; cv-ml agent (training); compliance agent (license review carried over from `docs/compliance/regulatory-threshold-audit-2026-05-22.md`).

## Context

`HotspotUNet` shipped at stage `-scaffold` with `from_pretrained()` raising
`NotImplementedError`. A first training run on synthetic procedurally-generated
tiles (`synthetic_v1`, see `scripts/generate_solar_hotspot_synthetic_dataset.py`)
advanced it to `-candidate` and demonstrated the training pipeline composes
end-to-end. The synthetic data trivially saturated pixel-level F1 / IoU at
1.0 — useful for pipeline validation, but uninformative about real-field
performance.

The model card promotion criteria require **real-data training on a documented
dataset with license + provenance recorded** before any further stage promotion
(`-shadow` or `-prod`). This ADR documents the choice of dataset for the first
real-data step.

## Decision

Adopt the **InfraRed Solar Module Anomaly Dataset (IRSAD)** maintained by
Raptor Maps as the first real-data training source.

- **Source**: <https://github.com/RaptorMaps/InfraredSolarModules>
- **License**: MIT (verified 2026-05-22 via the repo's `LICENSE` file).
- **Citation**: Bommert et al., *Drone-Based Distributed Photovoltaic
  System Inspection*, ICLR 2020 AI for Earth Sciences workshop. DOI:
  <https://ai4earthscience.github.io/iclr-2020-workshop/papers/ai4earth22.pdf>
- **Content**: 20,000 grayscale thermal chips at 24×40 px, one PV module
  per chip, labelled with one of 12 anomaly classes.
- **Local checkout**: `_external/InfraredSolarModules/`; unzipped at
  `_external/InfraredSolarModules/extracted/InfraredSolarModules/`.

## Adapter (scripts/adapt_irsad_to_npz.py)

IRSAD is per-chip 12-class classification; `HotspotUNet` is per-pixel
binary segmentation. The adapter performs three jobs:

1. **Class-to-binary mapping**.
   - **Positive** (chip presents as warmer than baseline): `Hot-Spot`,
     `Hot-Spot-Multi`, `Cell`, `Cell-Multi`, `Diode`, `Diode-Multi`,
     `Cracking`.
   - **Negative** (chip not a hotspot pattern): `No-Anomaly`, `Shadowing`,
     `Soiling`, `Vegetation`, `Offline-Module`.

2. **Weak-label per-pixel mask synthesis** (positive chips only).
   Robust z-score threshold (`median + 1.5 × 1.4826 × MAD`) with a 2×2
   morphological opening. Fallback for flat chips (no pixels above
   threshold): top-decile cutoff. Negative chips get an all-zero mask.

3. **Spatial resize 40×24 → 256×256** via PIL bilinear (image) / nearest
   (mask). Intensity remap uint8 [0,255] → degC-like [10.0, 50.0] —
   non-radiometric, but in the range the model trained on synthetic_v1
   has already seen, easing distribution transfer if the path ever
   includes a two-stage synthetic-then-IRSAD pretrain.

Subset: 4002 train + 999 val (~25% of IRSAD), stratified by class.

## Why IRSAD (vs. alternatives)

- **Public, MIT-licensed, well-documented**. No data-use agreement needed.
- **Smallest plausible step from synthetic to real**. Module chips are an
  abstraction over an actual flight; the gap to a customer ortho is
  smaller than going from synthetic straight to a noisy field capture.
- **Class taxonomy is rich enough** that we can map it onto the
  hotspot-vs-not target without losing too much signal (the seven
  positive classes are all real thermal warm-region anomalies).
- **Workflow precedent**. IRSAD is the most-cited public PV thermal
  benchmark; using it gives the platform a published lineage when the
  card is reviewed externally.

### Rejected alternatives

- **Customer flight captures with operator-drawn polygons**. Would be
  richer per-image (full ortho tiles, not 24×40 chips) but is gated on
  customer agreements and label review. Tagged for a future ADR when a
  customer dataset is signed off.
- **Larger synthetic generator**. Increases volume without crossing the
  synthetic/real boundary, so does not satisfy the `-shadow` criterion.
- **HuggingFace PV-thermal datasets**. Several candidates exist
  (`pv-anomaly`, etc.) but none have license + curation as documented
  as IRSAD. Re-evaluate when one shows a clear license + paper trail.

## Consequences

### Positive

- `HotspotUNet` advances from `-candidate` (synthetic-only) to a
  real-data-trained `0.2.0-candidate` with a documented dataset
  provenance trail. The path to `-shadow` is unblocked pending the
  post-training eval thresholds the model card prescribes.
- Establishes the adapter pattern for converting public per-chip
  classification datasets to per-pixel segmentation training data. The
  same pattern can be reused for future datasets (e.g., domain transfer
  from substation per-component thermal patches).
- Documents the weak-label limitation explicitly (mask synthesised from
  threshold, not hand-annotated) so future readers / reviewers know
  exactly what the model has seen.

### Negative

- **Weak-label noise**: the per-pixel masks for positive chips are
  thresholded, not hand-annotated. The model's fine-grained spatial
  accuracy is bounded by how well that threshold isolates the actual
  warm region. Errors of label commission (threshold catches sensor
  noise in a flat chip) and omission (threshold misses subtle warm
  regions in a low-contrast chip) flow directly into training. The
  fallback for flat chips (top decile) is a known label-noise source —
  some positive-class chips contain no visible defect signature, and
  the fallback marks an arbitrary 10% of pixels positive.
- **Aspect-ratio distortion**: 24:40 → 256:256 is a ~1.067× horizontal
  stretch. Accepted because the model is being trained from random
  init; production training on field data with native aspect can
  re-normalise.
- **Intensity remap is non-radiometric**: IRSAD chips are normalised
  intensity, not absolute temperature. The [10°C, 50°C] remap places
  the values in a plausible thermal range so the model's internals
  see distribution-like inputs, but absolute ΔT values from this
  checkpoint are NOT physically calibrated.

### Out of scope (for this ADR; explicit follow-ups)

- Two-stage training (synthetic pretrain → IRSAD fine-tune). Worth
  trying once the IRSAD-only baseline is established; document in a
  follow-up ADR if/when adopted.
- Active-learning or label-correction pass on the weak masks. The
  current weak labels are the lower bound; a small hand-annotated
  evaluation set would set the actual production threshold.
- Real customer-site flight evaluation. This is the next stage and is
  a prerequisite for `-prod` promotion. Tagged as a future ADR.
- Replacing the per-pixel segmentation contract with a per-chip
  classification head. IRSAD is natively classification; segmentation
  is the platform's contract. The two-stage chip-classifier + tile-
  segmenter is a more sophisticated architecture that may pay off
  later but is not required to advance this stage.

## Verification

- License: MIT, file at `_external/InfraredSolarModules/LICENSE`.
- Provenance manifest:
  `ml/training/solar/thermal/data/irsad_v1/MANIFEST.json` records
  seed, adapter parameters, source repo + license, citation, and
  per-class counts for both splits.
- Training run record:
  `ml/training/solar/thermal/checkpoints/training_run_irsad.json`
  (written by `scripts/train_solar_hotspot_irsad.py`).
- Candidate checkpoint:
  `ml/training/solar/thermal/checkpoints/hotspot_unet-0.2.0-candidate.pt`.
- Model card update: `ml/cards/solar/thermal/hotspot_unet.md` will be
  re-edited post-training with the real metrics and the data-provenance
  paragraph pointing at this ADR.
