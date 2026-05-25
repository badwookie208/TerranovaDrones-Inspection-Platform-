# ADR-0010: Methane `hyperspectral_plume_detector` first-neural-architecture decision

- **Status**: Proposed (architecture decision retained; sibling dataset-selection ADR-0009 was WITHDRAWN 2026-05-25 after adoption-time inspection found Stanford 2024-2025 is ground-truth-only. The architecture decision in this ADR — per-pixel CNN + learned-threshold baseline + Transformer rejected for Stage 1 — is **dataset-agnostic** and survives any future Stage 1 re-selection. See the 52nd audit-doc follow-up for the Stanford withdrawal finding and the deferred re-selection plan.)
- **Date**: 2026-05-25
- **Domain**: Oil & gas (methane) — `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py`
- **Decision-makers**: cv-ml agent (architecture); thermography agent (retrieval input contract); platform owner.
- **Sibling-to**: ADR-0009 (dataset selection). ADR-0010 lands the **architecture** decision that ADR-0009 explicitly deferred to the adoption workstream's pre-training step.

## Honest scope statement — read first

ADR-0009 selected the Stanford 2024-2025 Controlled Methane Releases dataset (CC-BY 4.0) as the Stage 1 training corpus for the `hyperspectral_plume_detector` head, with NASA EMIT V002 as the held-out-site validation pair. ADR-0009's integration plan step 4 explicitly named "first-neural-architecture decision" as an open question with three candidate architectures: (a) small per-pixel CNN, (b) hyperspectral-aware Transformer, (c) learned-threshold-over-retrieval.

**This ADR commits to a specific architecture choice + a baseline-comparison protocol.** It is narrowly scoped — no candidate enumeration framework (that was ADR-0008), no dataset selection (that was ADR-0009), just the architecture decision + the comparison baselines the adoption workstream's promotion rule depends on.

This ADR does NOT land the adapter, the trainer, the training run, or the model card update — all are tagged for the adoption workstream that follows.

## Context

### Current state

`hyperspectral_plume_detector-0.1.0-scaffold` is rule-based per `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py::HyperspectralPlumeDetector`. The body computes `robust_z = (col_density - median) / (MAD * 1.4826)` on a 2-D column-density input map, thresholds at `HYPERSPECTRAL_Z_THRESHOLD` (default 3.0 σ), filters to connected components ≥ `HYPERSPECTRAL_MIN_PIXELS` (default 10 px), emits one `MethaneDetection` per connected component. **No learned parameters anywhere**; `from_pretrained()` raises `NotImplementedError` by design.

### Input contract — load-bearing

The platform's hyperspectral retrieval pipeline (per `thermography/extract/methane/contract.py`) emits **per-pixel column density (ppm·m)** as the `data` payload of a `MethaneExtraction` record with `modality = "hyperspectral"`. This is the input the existing rule-based head consumes; this is the input the new neural head MUST consume.

**Raw radiance cubes (many-wavelength tensors)** are NOT part of the platform's extraction contract — the retrieval-to-column-density step is upstream of `ml/inference/`. The contract boundary is a load-bearing platform decision (retrieval algorithms are vendor-specific + change frequently; the platform isolates ML inference from radiometric retrieval to keep model lifetimes from being tied to retrieval-algorithm lifetimes).

### Three candidate architectures (carry-over from ADR-0009)

| # | Architecture | Input shape | Output shape | Parameter count (rough) | CPU-trainable? | Lift over rule-based |
|---|---|---|---|---|---|---|
| (a) | Small per-pixel CNN | (B, 1, H, W) column density | (B, 1, H, W) plume probability | ~50K-200K (matches `ComponentClassifier` scale) | YES | Modest-to-high |
| (b) | Hyperspectral-aware Transformer (à la MethaneMapper UCSB) | (B, C_λ, H, W) raw radiance — **NOT IN PLATFORM CONTRACT** | (B, 1, H, W) plume probability + (B, 1, H, W) retrieved column density | ~10M-100M (Transformer scale) | NO (GPU required) | High but architecturally enormous |
| (c) | Learned-threshold-over-retrieval | (B, 1, H, W) column density + per-scene context (wind speed, scene mean, etc.) | (B,) per-scene threshold scalar OR (B, 1, H, W) per-pixel threshold | <1K (tiny MLP) | YES (trivially) | Minimal — barely-supervised rule-based |

---

## Decision

**The platform adopts architecture (a) — small per-pixel CNN — as the first neural architecture for `hyperspectral_plume_detector`.** Architecture (c) is adopted as the **baseline** the promotion rule requires architecture (a) to beat. Architecture (b) is explicitly rejected as out-of-scope for this Stage 1 adoption.

### Architecture (a) — small per-pixel CNN (the chosen first neural model)

- **Input**: `(B, 1, H, W)` single-channel column-density tiles (float32 ppm·m). Tile size 64×64 to match the existing `OgiPlumeDataset` + `SubstationComponentDataset` precedent + the platform's existing `in_channels=1` CNN conventions.
- **Output**: `(B, 1, H, W)` per-pixel plume probability via final sigmoid.
- **Architecture body** (rough sketch — the adoption workstream's trainer pins exact channels):
  - Stem: `Conv2d(1, 32, kernel=5, stride=1, padding=2) → BN → ReLU`
  - Block 1: `Conv2d(32, 64, kernel=3, stride=1, padding=1) → BN → ReLU → Conv2d(64, 64, kernel=3, stride=1, padding=1) → BN → ReLU`
  - Block 2: `Conv2d(64, 64, kernel=3, stride=1, padding=1) → BN → ReLU → Conv2d(64, 64, kernel=3, stride=1, padding=1) → BN → ReLU` (with residual connection)
  - Head: `Conv2d(64, 1, kernel=1) → Sigmoid`
  - **Spatial resolution preserved throughout** — no down/up-sampling. The head's purpose is per-pixel classification, not segmentation-via-pyramidal-pooling.
  - **Parameter count**: ~70-100K (in the range of `ComponentClassifier`'s ~150K, smaller than `PlantCounter`'s ~50K density-only body).
- **Loss**: focal-Tversky (the same loss the existing `OgiPlumeUNet` uses per `scripts/train_methane_ogi_synthetic.py` — class-imbalance-aware; well-validated on the platform's plume-detection pattern).
- **Why per-pixel-preserving (no U-Net encoder-decoder)**: the existing rule-based scaffold operates per-pixel; the input is already the retrieved column density at the target output resolution. A U-Net pyramidal-pooling structure would HURT here — methane plumes at satellite scale are often only 3-10 pixels wide; downsampling-then-upsampling would smear them. The OGI U-Net is correct for OGI because OGI plumes occupy large frame areas; the hyperspectral case is different.

### Architecture (c) — learned-threshold-over-retrieval (the baseline)

- **Input**: same `(B, 1, H, W)` column-density tile + per-scene context vector (`scene_mean`, `scene_median`, `scene_mad`, `wind_speed_m_per_s` if available from Stanford metadata, `instrument_id` one-hot).
- **Output**: `(B,)` per-scene threshold scalar in σ units. The threshold is then applied via `pixel_plume = (col_density - scene_median) / scene_mad > threshold`.
- **Architecture body**: 3-layer MLP, ~200 parameters total. Tiny.
- **Loss**: BCE on per-pixel plume predictions (after applying the predicted threshold).
- **Purpose**: this is the **fair baseline** that the per-pixel CNN must beat. The rule-based scaffold uses a fixed σ=3.0 threshold; the learned-threshold tunes σ per-scene based on context. If the CNN can't beat THIS baseline, the CNN's "intelligence" is just learning what a contextually-adjusted threshold would do — and a 200-parameter MLP is the lighter-weight solution.
- **Promotion logic**: per-scene threshold (c) is trained FIRST as the baseline; per-pixel CNN (a) must beat both (i) fixed σ=3.0 rule-based AND (ii) learned-threshold (c) by a documented margin (target: ≥ 0.10 F1 lift over (c) on the val split).

### Architecture (b) — hyperspectral-aware Transformer (REJECTED for Stage 1)

Three rejection reasons:

1. **Contract incompatibility**: architecture (b) consumes raw radiance cubes; the platform's extraction contract emits per-pixel column density (retrieval is upstream of `ml/inference/`). Adopting (b) would require breaking the contract OR adding a parallel raw-radiance input path through the extraction pipeline. Both are platform-architecture changes outside the scope of this adoption workstream.
2. **Compute incompatibility**: architecture (b) is GPU-required for training at any realistic scale. The platform's compute posture is single-laptop CPU (per the audit-doc compliance memory: "single-laptop posture"). Adopting (b) would either require GPU procurement OR cloud-GPU rental (out-of-scope for a Stage 1 adoption).
3. **Stage 1 vs Stage 2 distinction**: per the ADR-0007 + ADR-0006 precedent, Stage 1 is "advance ONE head off the synthetic / rule-based ceiling using a clean public corpus and minimal architectural lift". A Transformer is a Stage 2+ architectural exploration once the per-pixel CNN baseline is in place. Tagged for a future ADR-00xx if/when the platform has GPU compute + raw-radiance contract.

### Comparison matrix (the promotion rule the adoption workstream enforces)

| Variant | Trained? | Threshold | Promotion outcome |
|---|---|---|---|
| Rule-based (existing scaffold) | NO | Fixed σ=3.0 | Baseline; reported but not promoted (no learned weights → can't pass cv-ml hard rule for stage advancement) |
| Architecture (c) learned-threshold | YES (tiny MLP) | Learned per-scene σ | Reported as baseline. **Promoted to** `hyperspectral_plume_detector-0.2.0a-baseline.pt` (named `-baseline` to honest-scope its modest lift) IF best-epoch F1 > 0.10 over fixed-σ=3.0 |
| Architecture (a) per-pixel CNN | YES (~100K params) | Learned per-pixel | **PROMOTED to** `hyperspectral_plume_detector-0.2.0-candidate.pt` IF (i) best-epoch F1 > learned-threshold F1 by ≥ 0.10 AND (ii) non-degenerate confusion matrix (no "all-pixels-plume" or "all-pixels-clear" collapse) AND (iii) reachable plume area distribution covers ≥ 3 emission scales matching the Stanford ground-truth distribution. |

If architecture (a) fails to beat architecture (c) by the 0.10 F1 margin, ADR-0010's honest outcome is: **the per-pixel CNN approach is wrong; the methane hyperspectral problem is genuinely a threshold-tuning problem**, and the platform should consider architectures (b) Transformer (Stage 2) or a fundamentally different formulation. Architecture (c) becomes the operational head + the model stays at `0.2.0a-baseline` until a better architecture lands.

---

## Consequences

### Positive

- **Architecture choice is COMMITTED, not deferred.** The adoption workstream now has a concrete architecture to implement rather than a 3-way design debate. Total scope reduction: probably 2-3 days off the ADR-0009 "2-5 days" estimate.
- **Baseline-comparison protocol is rigorous.** Architecture (c) learned-threshold gives the per-pixel CNN a FAIR fight — a 200-parameter MLP that knows scene context is a stronger baseline than the rule-based fixed σ=3.0. This avoids the "any neural model beats no neural model" trivial promotion that wouldn't reflect genuine intelligence.
- **Architecture (b) Transformer is honestly tagged as Stage 2.** Not rejected forever — rejected for THIS adoption. The platform has a clear path to reconsider once compute posture changes OR the per-pixel CNN ceiling is hit.
- **Input-contract preservation.** Architecture (a) consumes the existing `MethaneExtraction.modality = "hyperspectral"` payload unchanged. No breaking change to the extraction → inference contract; no parallel raw-radiance pipeline.
- **CPU-trainable architecture matches platform compute posture.** Single-laptop training is feasible (estimated 30-60 min for the per-pixel CNN on the Stanford val-sized corpus; estimated 5-10 min for the learned-threshold baseline).

### Negative

- **Modest absolute lift over rule-based.** A per-pixel CNN on retrieved column density is fundamentally learning to be a smarter threshold + spatial-context filter. The lift over a context-aware learned threshold (architecture c) may be small. Honest negative: if (a) doesn't beat (c) by 0.10 F1, ADR-0010's architecture decision is admitted-wrong.
- **No joint retrieval + classification learning.** Architecture (a) inherits all the failure modes of the upstream retrieval (water-vapour cross-talk, BRDF-induced apparent column density, dark-target retrieval noise). A Transformer that learns retrieval + classification jointly could potentially solve those — but is out-of-scope per architecture (b) rejection reasons above.
- **No meteorological-context fusion in (a).** Stanford 2024-2025 ships rich meteorological data (wind, temperature, humidity, etc.) — architecture (a) does NOT consume any of that. Architecture (c) consumes wind speed via the per-scene context vector. This is a deliberate trade: (a) is a pure per-pixel visual classifier; (c) gets the meteorological-fusion benefit. The next architecture iteration could fold meteorology into (a) via per-scene context broadcasting; tagged as a Stage 2 enhancement.
- **Held-out cross-instrument generalisation may suffer.** Architecture (a) trained on Stanford's instrument mix (12 satellites) may not generalise to EMIT V002 — each retrieval algorithm has its own noise profile. The held-out evaluation pass is essentially a domain-generalisation test; the per-pixel CNN may need per-instrument normalisation that the architecture doesn't currently support. Tagged as the adoption-workstream's first major debugging risk.

### Out of scope (for this ADR; explicit follow-ups)

- **The trainer + adapter implementation.** This ADR fixes the architecture; the adopter codes it up.
- **Hyperparameter tuning** (learning rate, batch size, epochs, focal-Tversky α/β). Adoption-workstream concern.
- **Per-release mask-generation methodology.** Still an open adapter-design question per ADR-0009 Negative Consequences.
- **Per-instrument input normalisation** (z-score by instrument? min-max by retrieval algorithm? robust scaling?). Tagged as the adoption-workstream's first major debugging task.
- **Meteorological-context fusion in architecture (a).** Stage 2 enhancement; not Stage 1.
- **Transformer (architecture b) reconsideration.** Tagged for a future ADR if/when the platform has GPU compute + raw-radiance contract.

---

## Alternatives considered

### Alternative A — Skip the learned-threshold baseline; promote architecture (a) directly against rule-based fixed σ=3.0

Rejected. A learned per-pixel CNN beating a fixed σ=3.0 threshold is the LOWEST bar possible; any modest-quality neural model trivially passes. Architecture (c) is the harder fair-fight baseline. Adopting it as the comparison reference is rigorous discipline — the platform's "no fabricated metrics" stance extends to "no trivial promotions".

### Alternative B — Adopt architecture (b) Transformer despite contract + compute incompatibility

Rejected. The contract break (raw radiance through extraction) and compute break (GPU required) are both meaningful platform-architecture changes that should go through their own ADRs, not be folded into a Stage 1 adoption. The Transformer path is real future work but not THIS adoption.

### Alternative C — Adopt a U-Net (encoder-decoder)

Rejected. U-Net's pyramidal pooling is wrong for methane hyperspectral plumes which are often 3-10 pixels wide at satellite scale. The OGI head uses U-Net correctly because OGI plumes occupy large frame areas; the satellite-hyperspectral case is fundamentally different. Per-pixel-preserving architecture (a) is the right structural match.

### Alternative D — Adopt architecture (c) only; declare success at learned-threshold

Considered, rejected. Architecture (c) is 200 parameters — it's barely a "neural model". Per cv-ml hard rule, the head can technically advance to `-candidate` with any trained model, but the promotion is honest-scope only with a model that demonstrates genuine learning. The platform's commitment to neural-model adoption (per CLAUDE.md and the ADR-0006/0007 precedents) means architecture (a) is the right Stage 1 ambition. Architecture (c) is the baseline, not the destination.

### Alternative E — Wait for raw-radiance availability + GPU compute, adopt architecture (b) directly

Rejected. Indefinite wait is not a strategy. ADR-0010 lands the architecture that's achievable TODAY with the platform's current contract + compute posture. Future raw-radiance + GPU adoption is a separate decision when those preconditions are met.

---

## Verification

- **Existing rule-based scaffold body**: `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py` — confirmed rule-based + scaffold-stage at session start.
- **OGI U-Net architecture precedent**: `ml/inference/oil_gas/methane/models/ogi_plume_unet.py` — focal-Tversky loss + spatial-attention bottleneck precedent. Loss choice is carried over to architecture (a); architecture itself is NOT carried (OGI uses U-Net which is wrong for hyperspectral satellite plumes).
- **ComponentClassifier scale precedent**: `ml/inference/substation/models/component_classifier.py` — 3-block CNN, ~150K parameters; demonstrates that small CNNs can succeed on the platform's CPU compute posture (38-min 10-epoch training on 144K tiles).
- **MethaneExtraction contract**: `thermography/extract/methane/contract.py` confirms per-pixel column-density (ppm·m) input contract for hyperspectral modality. Raw radiance is NOT in the contract.
- **Stanford 2024-2025 dataset format expectations**: per the dataset's MODS metadata (retrieved 2026-05-25 via Stanford Digital Repository), the corpus is "Mixed Materials" = Data + Image + Text. The retrieval-product (column density) format is the natural unit of consumption for architecture (a); the meteorological time-series (gas flow + wind + temp + humidity + soil moisture + cloud + irradiance + sky images) is the natural unit of consumption for architecture (c)'s per-scene context vector.

---

## Cross-references

- **Dataset selection ADR**: `docs/adr/ADR-0009-methane-hyperspectral-first-real-data-adoption.md` (ADR-0010 unblocks ADR-0009's integration-plan step 4 by committing to a specific architecture).
- **Framework ADR**: `docs/adr/ADR-0008-methane-real-data-adoption.md` (the methane real-data adoption framework that ADR-0009 + ADR-0010 implement together).
- **Architectural precedents**:
  - `ml/inference/oil_gas/methane/models/ogi_plume_unet.py` (focal-Tversky loss precedent)
  - `ml/inference/substation/models/component_classifier.py` (small-CNN-on-CPU precedent)
  - `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py` (rule-based body to be replaced — but the input contract preserved)
- **Stage 1 selection ADR precedents**: ADR-0006 (agriculture GWHD), ADR-0007 (substation HF AndrzejDD). Both followed the "retrain existing CNN against new corpus" pattern. ADR-0010's "architect new CNN against new corpus" is the larger-lift variant.
- **Audit-doc follow-up**: `docs/compliance/regulatory-threshold-audit-2026-05-22.md` 51st follow-up (this ADR's drafting workstream).
