# ADR-0002: Substation thermal-anomaly bias-correction dataset format (synthetic v1)

- **Status**: Accepted
- **Date**: 2026-05-23
- **Domain**: Electrical substation — `ml/inference/substation/models/thermal_anomaly_detector.py` + `ml/training/substation/thermal_anomaly_train.py`
- **Decision-makers**: Platform owner; cv-ml agent (training); thermography agent (severity standards anchor); compliance agent (training-data IP, NERC CIP scrub plan for any future real data).

## Context

`ThermalAnomalyBiasCorrectionHead` shipped at stage `-scaffold` with the
training-script Dataset (`SubstationThermalAnomalyDataset.__getitem__`)
raising `NotImplementedError("pending dataset-format decision")`. The
runtime training smoke tests (`tests/test_training_smoke.py`, thirty-third
follow-up) had to fall back to Option B (monkeypatch the Dataset with a
fixed-shape in-memory stub) instead of exercising the real loader on
real on-disk tiles.

The blocker was not the loader code (trivially the same `np.load(...)`
shape any of the other four working datasets use) — it was the
**dataset-format decision** the head's training pipeline needs to lock
before any real-data ADR can build on top:

1. What feature vector does the inference-side head consume?
2. What target does the head regress toward?
3. How is the on-disk format laid out so the loader is uniform with
   the other four working synthetic-v1 datasets?
4. How is severity-class imbalance handled given NETA Table 100.18's
   thin upper tiers (critical defects are rare; the head must not
   under-weight them at loss time)?

This ADR lands those four decisions for the synthetic-v1 dataset. A
future ADR will land the real-data dataset once utility data-sharing
agreements unblock SCADA + O&M record joins.

## Decision

Adopt the following synthetic-v1 dataset format for the substation
thermal-anomaly bias-correction head.

### Inference-side shape match

The inference-side head is `ThermalAnomalyBiasCorrectionHead` at
`ml/training/substation/thermal_anomaly_train.py`:

- **`FEATURE_DIM = 19`** — verified by reading the head's class
  attribute. The layout is documented in the head's docstring: 5
  raw scalars + 4-way `inspection_load_class` one-hot + 10-way
  `component_class` one-hot.
- **Output**: `(B,)` float32 — the head produces a corrected
  `delta_t_phase_c` scalar per sample. This scalar feeds the
  rule-based NETA bucketing in
  `ml/inference/substation/models/thermal_anomaly_detector.py::_bucket_delta_t_phase`
  unchanged. The head does **not** learn the NETA tier boundaries
  themselves — those stay anchored to the standard.
- **Loss**: `delta_t_mse` (MSE over the scalar prediction vs the GT
  corrected ΔT). The training script's existing loss function
  composes end-to-end with the new Dataset.

### On-disk format (synthetic-v1)

Per-sample `.npz` tiles laid out exactly like the other four working
synthetic-v1 datasets (solar / methane / substation-component /
agriculture-crop-stress):

```
ml/training/substation/data/thermal_anomaly_synthetic_v1/
    train/
        tile_00000.npz       # "features" + "target" + "severity_class_id"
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
| `features` | float32 | `(19,)` | Per-component-pair feature vector — see head's docstring for the index layout. |
| `target` | float32 | `()` (scalar) | GT corrected `delta_t_phase_c` the head regresses toward. |
| `severity_class_id` | int64 | `()` (scalar) | NETA fused-tier index `0..4` (see below). QC metadata + reweighting hook; the current MSE loop does NOT consume it. |

The `__getitem__` returns the tuple `(features_tensor, target_tensor)`
to match the train loop's existing `inputs, targets = batch` unpacking;
the `severity_class_id` is reachable via the Dataset's optional
`get_severity_class_id(idx)` method for eval / sampler hooks.

### NETA Table 100.18 fused four-tier severity (confirmed against `config.py`)

The `severity_class_id` integer maps to the NETA fused encoding the
platform uses internally — verified verbatim against
`ml/inference/substation/config.py::NETA_SEVERITY_TIERS`:

| `severity_class_id` | Slug | ΔT_phase boundary (°C) | Source |
|---|---|---|---|
| 0 | `none` | ΔT < 1.0 | Sub-monitor; handled by the `_bucket_delta_t_phase` early-exit in the head |
| 1 | `monitor` | 1.0 ≤ ΔT ≤ 3.0 | `NETA_SEVERITY_TIERS["monitor"] = (1.0, 3.0)` |
| 2 | `minor` | 4.0 ≤ ΔT ≤ 14.0 | `NETA_SEVERITY_TIERS["minor"] = (4.0, 14.0)` |
| 3 | `major` | 15.0 ≤ ΔT ≤ 39.0 | `NETA_SEVERITY_TIERS["major"] = (15.0, 39.0)` |
| 4 | `critical` | ΔT ≥ 40.0 | `NETA_SEVERITY_TIERS["critical"] = (40.0, inf)` |

This is the **scaffold-grade fused encoding** carried in
`NETA_SEVERITY_TIERS`. It cross-frames the NETA Table 100.18 phase
comparison frame (1-3 / 4-15 / >15 °C, three tiers) with the ambient
comparison frame (1-10 / 11-20 / 21-40 / >40 °C, four tiers). The
fusion has a documented `TODO` in `config.py` for NETA-side reviewer
sign-off; the synthetic-v1 dataset honours the fused-tier encoding so
that downstream consumers (eval harness, future reweighting,
QC dashboards) see a single integer label that matches the platform's
internal severity slug exactly. **No NETA value is fabricated in the
generator** — every boundary is cross-referenced to `config.py`.

### Synthetic generator (`scripts/generate_substation_thermal_anomaly_synthetic_dataset.py`)

- **Scale**: 800 train + 200 val. Modest enough to commit to the repo
  if the platform owner decides to do so; large enough to demonstrate
  the loader composes end-to-end.
- **Seed**: `42` (matches the other synthetic-v1 generators).
- **Class imbalance** (realistic):
  - `none` 45 % / `monitor` 30 % / `minor` 15 % / `major` 7 % / `critical` 3 %.
  - The rare-critical posture matches real-world substation O&M
    punch-list statistics (critical defects are flagged in a small
    fraction of inspections; the majority of phase-comparison reads
    are either sub-monitor or in the monitor band).
- **Class-conditional feature distributions** anchored to the NETA
  ΔT bins, with peak-vs-ambient and load-percent ranges that keep the
  synthesised feature vector self-consistent (peak − phase_reference =
  ΔT_phase; load_percent floored per severity class so the NETA load
  gate at ≥ 30 % is always satisfied in the dataset).
- **GT target**: `target = raw_delta_t_phase_c + N(0, 0.05)`. For
  synthetic data there is no real ε / phase-ref bias to learn; the
  small jitter prevents trivial MSE = 0 and keeps the optimiser
  honest. Real-data swaps this for the operator-confirmed ΔT_phase
  from utility O&M records.

## Why this format (vs alternatives)

### Why `.npz` (vs HDF5, parquet, Zarr, raw NumPy)

`.npz` is what every other working dataset in the platform uses
(`solar/thermal/data/synthetic_v1`, `oil_gas/methane/data/synthetic_v1`,
`substation/data/synthetic_v1`, `agriculture/data/synthetic_v1`).
Picking the same format here means:

- The smoke test helper `_write_*` patterns transfer with a one-line
  edit per script.
- The Dataset class body is the same `np.load(...) -> torch.from_numpy(...)`
  pattern; reviewers reading any one Dataset have read all five.
- No new runtime dependency (HDF5 needs `h5py`; parquet needs
  `pyarrow`; Zarr needs `zarr`). Per the platform's hard rule on
  dependencies + per the IP framework Section 3 license inventory
  posture, every avoided dependency is one fewer license + CVE
  surface to track.
- The MANIFEST.json sidecar carries the per-class fractions + the
  feature-layout key, so the on-disk corpus is self-describing
  without a separate schema file.

Rejected alternatives:

- **HDF5 single-file dataset.** Stronger random access at scale, but
  requires `h5py` (a new pinned dependency) and the .npz pattern
  already handles 800-2000-sample synthetic-v1 sets without I/O
  pressure on a single laptop.
- **Parquet / Arrow rows-of-features.** Better for tabular ML; the
  per-sample featureset here is 19 floats + 1 scalar target + 1 int —
  on the boundary of "row-store wins" vs "per-sample file wins". The
  per-sample file pattern keeps the smoke-test helper trivial.
- **Raw NumPy `.npy` per-array.** Two files per sample (features +
  target + severity_class_id = three files per sample) triples the
  inode count and complicates the loader; `.npz` collapses them
  cleanly.

### Why 800 + 200 (vs 1000 + 200, vs smaller, vs larger)

- **1000 + 200** is the agriculture crop_stress precedent; **800 + 200**
  is a deliberate shave for the substation thermal-anomaly case because:
  - The feature vector is 19 floats, not a (5, H, W) tile — the
    per-sample disk footprint is ~ 100 bytes vs ~ 1 MB. The train+val
    pair is < 100 KB on disk so we have more room to dial scale at
    review time.
  - The brief explicitly asks for 800 + 200 on this dataset.
- **Larger (e.g., 8000 + 2000)** would make the synthetic-v1 closer to
  a real corpus but does NOT advance the model past `-candidate` —
  synthetic-only training does not justify any stage promotion beyond
  candidate per the model card promotion criteria.
- **Smaller (e.g., 200 + 50)** would not stress the loader enough to
  catch shape-mismatch regressions at smoke-test time.

### Why a scalar regression target (vs 5-class classification head)

The brief floats a 5-class severity head as an alternative target. The
inference-side head is structurally a **regression** head: its forward
returns a single float per sample, and the NETA bucketing is a
rule-based downstream step. Swapping to a classification target would
require:

- Re-architecting `ThermalAnomalyBiasCorrectionHead.forward` to emit
  5 logits.
- Re-writing `delta_t_mse` to a cross-entropy / focal loss.
- Re-writing the head's output contract to feed an integer tier, not
  a corrected ΔT, into the rule-based NETA bucketer — losing the
  ε / phase-ref bias-correction signal that motivates the head's
  existence in the first place.

The inference-side head is what it is; we honour its shape. The
`severity_class_id` field on the npz is the bridge: present on every
sample, available to a future focal-tversky α = 0.7 reweighting hook
(brief's recommendation), but not required by the current MSE loop.

### Why focal-tversky α = 0.7 is documented but not wired

Per the brief, the rare-critical class needs special loss weighting
once real data lands. Focal-tversky with α = 0.7 is the cross-domain
default we use elsewhere (solar hotspot UNet, methane OGI). For the
synthetic-v1 dataset the imbalance is modest (3 % critical) and the
target is a scalar regression — focal-tversky is a segmentation loss
that doesn't transfer 1:1. The bridge: a per-severity-class sample
weight in the MSE itself (e.g., weight critical samples 5× higher) is
the obvious next step once the real-data ADR lands. For synthetic-v1
the MSE loop stays plain.

## Consequences

### Positive

- `SubstationThermalAnomalyDataset.__getitem__` no longer raises
  `NotImplementedError`. The training-smoke test for this script
  migrates from Option B (monkeypatch) to Option A (real on-disk
  tiles via the new generator), removing one of the two remaining
  Option B helpers.
- The on-disk format is uniform with the other four working
  synthetic-v1 datasets — reviewers reading the substation thermal
  anomaly dataset have already seen the pattern. The MANIFEST.json
  sidecar makes the corpus self-describing.
- The `severity_class_id` QC field is the affordance for the future
  class-imbalance reweighting hook without re-cutting the dataset.
- The NETA tier boundaries are cross-referenced verbatim to
  `ml/inference/substation/config.py` — no fabricated thresholds.

### Negative

- **Synthetic-only**: the bias-correction signal the head is supposed
  to learn (residual ε / phase-ref selection error) is **absent** by
  construction in the synthetic generator. The head will converge to
  the identity function on this dataset; that's the expected outcome
  for a `-candidate` stage and is honestly documented in the model
  card. Real-data training is the only way to learn an actual bias
  correction.
- **The fused NETA tier encoding** carries an unresolved
  `TODO` in `config.py` (NETA-side reviewer sign-off on the
  phase-vs-ambient cross-frame fusion). The synthetic generator
  honours the fused encoding as-is; if the NETA reviewer changes the
  fusion the generator + the model card severity table must be
  re-issued in lockstep.
- **No real load-context / SCADA join** is exercised. The 19-feature
  vector synthesises `load_percent` + `inspection_load_class`
  per-sample; a real corpus would join SCADA into the per-bay
  inspection record, which is gated on utility data-sharing
  agreements.

### Out of scope (for this ADR; explicit follow-ups)

- **Real utility O&M record joins.** Tagged for a future ADR once
  the compliance agent lands a utility data-sharing agreement that
  authorises SCADA + O&M punch-list pulls per the model card.
- **Focal-tversky / sample-weighted MSE wiring.** Documented above
  as the obvious next step; not wired in this ADR because synthetic
  imbalance is modest and the MSE loop is fine for the
  `-candidate` stage.
- **NETA cross-frame fusion sign-off.** Already a `TODO` in
  `config.py`; this ADR does not unblock that — it consumes the
  fusion as-is.
- **Bias-correction performance evaluation.** The training-smoke
  test only verifies the loop composes end-to-end. Held-out-site
  eval against real data is the gate to `-shadow` / `-prod`.

## Verification

- **Inference-side head shape match**: `ThermalAnomalyBiasCorrectionHead.FEATURE_DIM == 19`
  cross-checked against the class attribute at
  `ml/training/substation/thermal_anomaly_train.py`. `__getitem__`
  raises `ValueError` if the on-disk `features` array doesn't match.
- **NETA Table 100.18 thresholds**: cross-referenced verbatim to
  `ml/inference/substation/config.py::NETA_SEVERITY_TIERS`. The
  generator's `DELTA_T_RANGES_C` table is the inverse: it generates
  ΔT values within each tier's `(lo, hi)` range so the resulting
  `severity_class_id` matches what `_bucket_delta_t_phase` would
  emit on the synthesised features.
- **Generator output structure**: matches the other four working
  synthetic-v1 datasets exactly — `<root>/<split>/tile_*.npz` +
  `MANIFEST.json` at the root.
- **Training-smoke test migration**: `tests/test_training_smoke.py`
  drops `_FixedSubstationThermalAnomalyDataset` and exercises the
  real `SubstationThermalAnomalyDataset` against tiny on-disk tiles
  written by a smoke-test-scaled invocation of the new generator's
  internal sample-generator function.
- **Model card update**: `ml/cards/substation/thermal_anomaly_detector.md`
  carries a new "Training data — synthetic v1" subsection pointing
  at the generator + this ADR.
- **IP framework refresh**: `compliance/frameworks/intellectual_property.md`
  §4.2 row for substation training data is refreshed from "synthetic
  generator TBD" to the new generator path + platform-owner
  copyright.

## Cross-references

- Inference head: `ml/inference/substation/models/thermal_anomaly_detector.py`
- Training scaffold: `ml/training/substation/thermal_anomaly_train.py`
- Model card: `ml/cards/substation/thermal_anomaly_detector.md`
- NETA fused-tier constant: `ml/inference/substation/config.py::NETA_SEVERITY_TIERS`
- Generator: `scripts/generate_substation_thermal_anomaly_synthetic_dataset.py`
- Companion ADR: `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md`
  (precedent for ADR shape + license posture for a separate domain)
- Compliance refresh: `compliance/frameworks/intellectual_property.md` §4.2
- Audit-doc follow-up: `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
  thirty-fourth follow-up
