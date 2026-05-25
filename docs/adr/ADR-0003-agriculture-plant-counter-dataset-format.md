# ADR-0003: Agriculture plant-counter density-map dataset format (synthetic v1)

- **Status**: Accepted
- **Date**: 2026-05-23
- **Domain**: Agriculture — `ml/inference/agriculture/models/plant_counter.py` + `ml/training/agriculture/plant_counter_train.py`
- **Decision-makers**: Platform owner; cv-ml agent (training); compliance agent (training-data IP, CIPSEA flow-through for any future real data).

## Context

`PlantCounter` shipped at stage `-scaffold` with the training-script
Dataset (`PlantCountDataset.__getitem__`) raising
`NotImplementedError("pending dataset-format decision")`. Like the
substation thermal-anomaly case (ADR-0002), the runtime training smoke
tests (`tests/test_training_smoke.py`, thirty-third follow-up) had to
fall back to Option B (monkeypatch with a fixed-shape stub) instead of
exercising the real loader on real on-disk tiles.

The blocker was the **dataset-format decision** the head's training
pipeline needs to lock before any real-data ADR (TerraSentia /
UAV-PlantCounting / Agriculture-Vision subset / customer-labelled
captures) can build on top:

1. What input shape does the inference-side head consume?
2. What target representation does density-map regression need?
3. How is the on-disk format laid out so the loader is uniform with the
   other four working synthetic-v1 datasets?
4. How is plant-density variance modelled so the training distribution
   spans the realistic per-tile count range?

This ADR lands those four decisions for the synthetic-v1 dataset.

## Decision

Adopt the following synthetic-v1 dataset format for the plant-counter
density-map head.

### Inference-side shape match

The inference-side head is `PlantCounter` at
`ml/inference/agriculture/models/plant_counter.py`:

- **Input**: `(B, in_channels, H, W)` float32; `in_channels = 3` for
  RGB. `forward` validates `ndim == 4` and feeds the tower directly —
  the head expects pre-normalised RGB in roughly `[0, 1]` (the
  inference adapter divides by 255 if `red.max() > 1.5` per the
  `predict` adapter).
- **Output**: `{"density_map": Tensor[B, 1, H, W]}` — non-negative
  per-pixel density values. The inference adapter integrates the
  density map over per-row or per-tile geometry to emit the
  `plant_count` field on each `AgricultureDetection`.
- **Loss**: `nn.MSELoss()` between the predicted density map and the
  GT density map. The training script's existing loss composes
  end-to-end with the new Dataset.

### On-disk format (synthetic-v1)

Per-tile `.npz` files laid out exactly like the other four working
synthetic-v1 datasets:

```
ml/training/agriculture/data/plant_counter_synthetic_v1/
    train/
        tile_00000.npz       # "input" + "density" + "plant_count_gt"
        tile_00001.npz
        ...
    val/
        tile_00000.npz
        ...
    MANIFEST.json
```

Each `.npz` carries:

| Array | dtype | Shape | Role |
|---|---|---|---|
| `input` | float32 | `(3, H, W)` | RGB tile in `[0, 1]`; channel order `(red, green, blue)` matching the inference adapter's per-band dict. |
| `density` | float32 | `(1, H, W)` | Sum of per-centroid normalised 2D Gaussians. Per-tile invariant: `round(sum(density)) == plant_count_gt`. |
| `plant_count_gt` | int64 | `()` (scalar) | Number of plant centroids sampled. QC + future-eval field; the model learns from the density map and the inference adapter integrates back. |

`__getitem__` returns `{"input": ..., "density": ...}` (the dict shape
the train loop indexes via `batch["input"]` / `batch["density"]`). The
`plant_count_gt` is reachable via the Dataset's optional
`get_plant_count_gt(idx)` method for eval / sampler hooks.

### Synthetic generator (`scripts/generate_agriculture_plant_counter_synthetic_dataset.py`)

- **Scale**: 800 train + 200 val tiles at 256 × 256.
- **Seed**: `42` (matches the other synthetic-v1 generators).
- **Plant-count distribution**: log-normal (`mean_log = 3.5`,
  `sigma_log = 0.8`) clamped to `[0, 200]`. The clamp catches the
  long tail; the log-normal shape matches the real-world per-tile
  variance where most tiles have 30-80 plants and a small fraction
  reach ~200 (dense canopy / late-stage stand counts).
- **Plant appearance**: per-centroid green-channel-dominant ellipse
  with 3-5 px half-axes, soil-coloured background (warm
  brown-grey), light per-pixel intensity noise. Centroids near tile
  edges paint partial plants (matches what the density-map GT has
  to deal with at row ends).
- **Density map**: per-centroid 2D Gaussian (σ = 4 px, matching the
  plant-appearance radius). Each Gaussian is re-normalised over its
  in-tile support so `sum(kernel) == 1.0` even when the centroid
  falls near an edge. Summing all kernels gives the per-tile density
  map whose total integrates to `plant_count_gt`.

### Per-tile ground-truth invariant

The Gaussian-kernel-per-centroid pattern is the **standard
density-map ground-truth representation** for plant- and
crowd-counting tasks. The platform's specific contract: the per-tile
sum of the density map equals the per-tile plant count after
rounding. The generator verifies this in the MANIFEST.json
`density_vs_count_max_abs_error` summary (max over the split).

## Why this format (vs alternatives)

### Why `.npz` (vs HDF5, parquet, Zarr, COG)

Identical reasoning to ADR-0002: `.npz` is what every other working
dataset in the platform uses (`solar/thermal`, `oil_gas/methane`,
`substation/component`, `agriculture/crop_stress`). Picking the same
format here keeps the loader pattern uniform across all six training
scripts, avoids a new pinned dependency (`h5py` / `pyarrow` / `zarr`),
and lets the MANIFEST.json sidecar describe the corpus self-
sufficiently.

Rejected alternatives:

- **HDF5 single-file dataset.** Better random access at scale, but a
  256 × 256 × 3 tile is 768 KB; 800 + 200 tiles is < 1 GB on disk
  — within easy reach of the per-sample `.npz` pattern.
- **COG (Cloud-Optimised GeoTIFF).** The platform uses COG for
  orthos / processed deliverables (`backend/jobs/photogrammetry`),
  but the training tiles are pre-cut, ungeoreferenced, single-band
  intensity matters more than spatial-projection metadata. COG
  brings rasterio + georeferencing overhead the trainer doesn't
  use.
- **PNG / JPEG image files + per-tile JSON sidecars.** Lossy or
  large-on-disk; doesn't carry the density-map array as a
  first-class peer to the input.
- **WebDataset / tar shards.** Optimised for distributed training
  on TB-scale corpora; overkill for an 800-tile synthetic-v1.

### Why 800 + 200 (vs 1000 + 200, vs larger)

- **1000 + 200** is the agriculture crop_stress precedent and would
  also be reasonable here. The brief explicitly asks for **800 + 200**
  on this dataset.
- The smaller train split keeps the generator output footprint under
  ~600 MB (800 tiles × 768 KB raw + compression savings via
  `np.savez_compressed`). Modest enough to commit to the repo if
  the platform owner chooses to.
- Larger (e.g., 8000 + 2000) would not advance the model past
  `-candidate` — synthetic-only training does not justify any
  stage promotion beyond candidate per the model card promotion
  criteria.

### Why log-normal plant-count distribution

Real UAV captures of corn / soybean / specialty-crop fields show a
heavy right tail in per-tile plant counts: the median is in the
30-80 range, but dense-canopy late-stage / specialty-crop tiles can
exceed 150 plants. A uniform distribution over `[0, 200]` would
oversample the dense tail and undersample the operationally common
30-80 range. Log-normal matches the empirical pattern.

### Why density-map regression (vs point detection / object detection)

Density-map regression is the **dominant published approach** for
plant counting and crowd counting because:

- The per-plant feature is small (3-5 px at typical UAV GSD) — too
  small for sliding-window detection without spurious clusters.
- Integrating the density map over an arbitrary region (per row,
  per tile, per zone) is a clean linear operation; the inference
  adapter already does this for both whole-tile and per-row
  geometries.
- The training target is a smooth differentiable surface, which is
  friendlier to MSE optimisation than a discrete-point GT.

The model card already documents this; the dataset format honours it.

### Why fixed σ = 4 px (vs adaptive per-centroid σ)

Adaptive σ scaled to inter-plant distance is the well-known
improvement (Zhang et al. 2016) for crowd counting. For synthetic-v1
the plants are uniformly random per-tile, so inter-plant distance
varies wildly within a tile; a fixed σ matched to the plant-
appearance radius is the safer baseline and is honest about the
synthetic data's limits. Real-data work can switch to adaptive σ in
the follow-up dataset ADR.

## Consequences

### Positive

- `PlantCountDataset.__getitem__` no longer raises
  `NotImplementedError`. The training-smoke test for this script
  migrates from Option B (monkeypatch) to Option A (real on-disk
  tiles via the new generator), removing the second of the two
  remaining Option B helpers.
- The on-disk format is uniform with the other four working
  synthetic-v1 datasets — reviewers reading any one Dataset have
  read all six.
- The `plant_count_gt` QC field is the affordance for the future
  eval-harness MAE / MAPE check (per the model card's pending
  metrics table) without re-cutting the dataset.
- The per-tile invariant (`round(sum(density)) == plant_count_gt`)
  is verified at generation time and recorded in the MANIFEST.json
  sidecar.

### Negative

- **Synthetic-only**: the head trained on these tiles will learn to
  count green ellipses on a soil background. Real UAV captures
  carry real lighting variation, soil-texture heterogeneity, row
  geometry, weed interference, and lodging — none of which are
  modelled here. The candidate-stage checkpoint is honest about
  this in the model card's "Known failure modes" section.
- **Row geometry is absent.** The synthetic tiles are unstructured
  random plant placements; the inference adapter's row-aware
  integration path is not exercised by training. That's fine for
  a density-map head (the head learns per-pixel density, not row
  structure) but means the training distribution diverges from the
  inference distribution on this axis.
- **No per-channel reflectance calibration.** The RGB channels are
  intensity-space `[0, 1]`; a real UAV capture would carry a
  reflectance panel or DLS-based calibration. The synthetic data
  treats this as out of scope (the head consumes intensity-space
  input per its inference adapter today).

### Out of scope (for this ADR; explicit follow-ups)

- **Real UAV plant-count corpora.** TerraSentia / UAV-PlantCounting
  derivatives / Agriculture-Vision subset / customer-labelled
  captures — each is gated on a license + provenance check per the
  cv-ml hard rule. Tagged for a future ADR per dataset.
- **Adaptive Gaussian kernel σ.** Standard improvement for the
  real-data case; not wired here.
- **Row-aware tile synthesis.** Would better match the inference
  adapter's row-integration path; not synthesised here because the
  density-map target is row-agnostic.
- **Lodging / weed / sun-glint augmentation.** Listed in the model
  card's "Known failure modes" as the open accuracy gaps; not
  synthesised here.

## Verification

- **Inference-side head shape match**: `PlantCounter.forward` expects
  `(B, 3, H, W)` and emits `{"density_map": Tensor[B, 1, H, W]}`.
  The generator writes `input` at `(3, H, W)` and `density` at
  `(1, H, W)`; the train loop's `batch["input"]` / `batch["density"]`
  indexing composes cleanly with the head.
- **Per-tile invariant**: the generator's MANIFEST.json carries
  `train_stats.density_vs_count_max_abs_error` and
  `val_stats.density_vs_count_max_abs_error`. Both are bounded
  by floating-point precision (≪ 1.0) for any centroid that lies
  inside the tile; the in-tile-support re-normalisation makes the
  per-kernel sum exactly 1.0 even for edge centroids.
- **Generator output structure**: matches the other four working
  synthetic-v1 datasets exactly — `<root>/<split>/tile_*.npz` +
  `MANIFEST.json` at the root.
- **Training-smoke test migration**: `tests/test_training_smoke.py`
  drops `_FixedPlantCountDataset` and exercises the real
  `PlantCountDataset` against tiny on-disk tiles written by a
  smoke-test-scaled invocation of the new generator's internal
  tile-generator function.
- **Model card update**: `ml/cards/agriculture/plant_counter.md`
  carries a new "Training data — synthetic v1" subsection pointing
  at the generator + this ADR.
- **IP framework refresh**: `compliance/frameworks/intellectual_property.md`
  §4.2 row for agriculture plant-counter training data is refreshed
  from "synthetic generator TBD" to the new generator path +
  platform-owner copyright.

## Cross-references

- Inference head: `ml/inference/agriculture/models/plant_counter.py`
- Training scaffold: `ml/training/agriculture/plant_counter_train.py`
- Model card: `ml/cards/agriculture/plant_counter.md`
- Generator: `scripts/generate_agriculture_plant_counter_synthetic_dataset.py`
- Companion ADR: `docs/adr/ADR-0002-substation-thermal-anomaly-dataset-format.md`
  (synthetic-v1 sibling for the substation domain)
- Crop-stress generator precedent:
  `scripts/generate_agriculture_crop_stress_synthetic_dataset.py`
- Compliance refresh: `compliance/frameworks/intellectual_property.md` §4.2
- Audit-doc follow-up: `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
  thirty-fourth follow-up
