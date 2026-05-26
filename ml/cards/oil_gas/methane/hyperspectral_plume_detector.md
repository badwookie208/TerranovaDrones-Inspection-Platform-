# Model card: `hyperspectral_plume_detector`

> ## Stewardship status (2026-06-21)
>
> Methane is in platform stewardship mode per [ADR-0025](../../../../docs/adr/ADR-0025-platform-focus-solar-substation.md). This head's Stage 2 path (ADR-0015 / ADR-0016 EMIT V002 positive selection, Proposed pending real authorization) remains valid + cite-able but is NOT actively advancing. The `0.2.0-candidate` (AVIRIS-NG Stage 1) stays operational. Reactivation requires ADR-0025 supersession.

Model version (current stage): **`hyperspectral_plume_detector-0.2.0-candidate`** (promoted 2026-05-25 per ADR-0011 from the AVIRIS-NG California real-data training run; ADR-0010 architecture (a) per-pixel CNN)

> ## Real-data training run (2026-05-25, PROMOTED to `0.2.0-candidate`)
>
> Per ADR-0011 (selection, supersedes withdrawn ADR-0009) + ADR-0010
> (architecture decision), the platform adopted ORNL DAAC's
> AVIRIS-NG California 2016-2017 dataset (DOI `10.3334/ORNLDAAC/1727`;
> Thorpe et al. 2019; CC0 via NASA Earth Science Data Policy default)
> as the Stage 1 first-real-data corpus. The adoption workstream
> completed 2026-05-25; this head is now at `0.2.0-candidate`.
>
> **The head's architecture has changed**: the prior `0.1.0-scaffold`
> body was rule-based `median + MAD` z-score thresholding (no learned
> parameters). The new `0.2.0-candidate` body is the **per-pixel CNN**
> from ADR-0010 architecture (a) — ~130K params; stem + 2 residual
> blocks + 1×1 head; spatial-resolution-preserving; CPU-trainable.
> The CNN class lives at
> `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector_neural.py`
> as `HyperspectralPlumeDetectorCNN`; the inference wrapper class
> `HyperspectralPlumeDetectorNeural` matches the rule-based class's
> `predict()` API for orchestrator-side composition without changes.
>
> ### Training-run summary
>
> - **Corpus**: 100 AVIRIS-NG California flight lines (subset of the 612
>   in the ORNL DAAC collection) → 90 train / 10 val per-flight split →
>   87,068 train + 10,000 val tiles at 64×64 px single-channel column
>   density (ppm·m). Adapter at
>   `scripts/adapt_aviris_ng_california_to_npz.py`.
> - **Tile sampling**: keep all positive-pixel tiles + 5× random negative
>   tiles per scene (capped at 1,000 tiles/scene). Without sampling the
>   stride-64 tiling produced 1.1M+ tiles which would have made training
>   10-40 hours; the sampling reduced the train corpus to 87k tiles
>   while preserving learning signal.
> - **Plume threshold for supervised label**: 200 ppm·m (load-bearing
>   adapter parameter; documented in
>   `ml/training/oil_gas/methane/data/hyperspectral_aviris_ng_california_v1/MANIFEST.json`).
> - **Trainer**: `scripts/train_methane_hyperspectral_aviris_ng_california.py`.
>   AdamW lr=1e-3, weight_decay=1e-4, batch_size=16, 10 epochs CPU.
>   Focal-Tversky loss (α=0.7, β=0.3, γ=1.5) — carryover from
>   `OgiPlumeUNet` precedent.
> - **Wall-clock**: 87.3 min on CPU (rule-based eval + learned-threshold
>   5 epochs + per-pixel CNN 10 epochs).
> - **Best epoch**: 8 (val_f1 = 0.9943, monotonic improvement from
>   epoch 0 = 0.9867).
>
> ### Three-way comparison (ADR-0010 promotion rule)
>
> | Variant | Best F1 | Precision | Recall | Verdict |
> |---|---|---|---|---|
> | Rule-based fixed-σ=3.0 (no train) | 0.0638 | 0.9302 | 0.0330 | baseline reference |
> | Learned-threshold MLP (architecture (c); 241 params) | **0.5744** (epoch 3, best) | 0.9978 | 0.4033 | **PROMOTED to `0.2.0a-baseline.pt`** (lift over rule-based: +0.5106 ≫ 0.10) — see baseline checkpoint provenance note below |
> | **Per-pixel CNN (architecture (a); 130K params)** | **0.9943** | **0.9920** | **0.9966** | **PROMOTED to `0.2.0-candidate.pt`** (lift over learned-threshold: +0.4199 ≫ 0.10; reachable_buckets=3/3 all emission scales; non-degenerate confusion) |
>
> **Baseline checkpoint provenance note (67th-follow-up M1)**: the
> `0.2.0a-baseline.pt` file as currently committed contains epoch-4
> (last-epoch) weights with val F1 = 0.5545, NOT the best-epoch
> (epoch 3) weights with F1 = 0.5744. The original baseline trainer
> returned the last-epoch model rather than tracking best-epoch state.
> The promotion-rule eval correctly used `best_f1 = 0.5744` so the
> decision-to-promote was sound; only the artifact-on-disk is the
> wrong epoch. Code fix landed in 67th-follow-up to track best state
> going forward; the historical baseline file is NOT retrained because
> (a) the 0.2.0a-baseline is a fair-fight reference, not a deployed
> head, (b) the CNN promotion margin (+0.42 F1) is robust to baseline
> epoch choice, (c) consistent with the 65th-follow-up "fix the claim,
> not the data" discipline.
>
> ### Honest scope caveats
>
> 1. **F1 = 0.9943 is inflated by label-derivation circularity.** The
>    supervised binary mask is derived from the same ch4.tif via
>    threshold (per the adapter design). The CNN learns to map "ch4
>    enhancement" → "above-threshold" which is a near-identity mapping
>    once spatial context is learned. The platform's signal-of-learning
>    is the **lift over the learned-threshold baseline** (0.42 F1) —
>    that quantity is NOT circularity-affected because both architectures
>    see the same supervised labels; only the CNN demonstrably learns
>    spatial structure beyond what a per-scene threshold can capture.
> 2. **California-only training geographic scope.** AVIRIS-NG California
>    2016-2017 is single-state scope. Production deployments at other
>    geographic / atmospheric / instrument distributions may degrade.
>    Held-out validation against NASA EMIT V002 (different instrument,
>    global scope) is the next step per ADR-0011 §Integration Plan
>    Step 8 — not done in this workstream; tagged as a separate
>    evaluation pass.
> 3. **No mass-flux quantification.** The head emits a binary plume
>    mask (per-pixel probability thresholded at 0.5). Converting to
>    kg/h mass-flux requires per-pixel ground area (from `geo/`) and a
>    Gaussian-plume inversion (in `thermography/classify/methane.py`).
>    Same posture as the rule-based scaffold; quantification deferred
>    to downstream classify stage.
> 4. **Stays at `-candidate`, NOT `-shadow`.** Per the cv-ml hard rule:
>    val split is from the SAME 100-flight corpus via per-flight
>    partition (10 held-out flights). NOT a held-out-customer-site.
>    `-shadow` advancement remains gated on per-tenant Candidate 6
>    operator LDAR validation OR EMIT V002 held-out cross-instrument
>    generalisation pass.
> 5. **Per-pixel CNN inference replaces rule-based predict().** The
>    `HyperspectralPlumeDetectorNeural` wrapper class in the new module
>    is the operational head; orchestrators that previously imported
>    the rule-based `HyperspectralPlumeDetector` need a code change to
>    import the neural variant. The rule-based class body is preserved
>    on disk for diagnostic comparison; not retired in this workstream
>    (operator may choose to retire it after `-shadow` advancement).
>
> ### CC0 + voluntary citation (per ADR-0011)
>
> CC0 has NO required attribution; the platform commits citation as
> best practice:
>
> > Thorpe, A.K., B.D. Bue, D.R. Thompson, and R.M. Duren. 2019.
> > *Methane Plumes Derived from AVIRIS-NG over Point Sources across
> > California, 2016-2017*. ORNL DAAC, Oak Ridge, Tennessee, USA.
> > `https://doi.org/10.3334/ORNLDAAC/1727`. Distributed via NASA
> > Earth Science Data and Information Policy → Creative Commons
> > Zero (CC0).
>
> The citation string is hard-coded as `CITATION_VERBATIM` in
> `scripts/adapt_aviris_ng_california_to_npz.py`.
>
> ### Cross-instrument held-out evaluation (NASA EMIT V002, 2026-05-25)
>
> Per ADR-0011 §Integration Plan Step 8, the `0.2.0-candidate`
> checkpoint was evaluated against 30 EMIT V002 plume complexes (DOI
> `10.5067/EMIT/EMITL2BCH4PLM.002`) — a strong out-of-distribution
> test: different instrument (satellite ISS), different retrieval
> algorithm, different geographic scope (global; the 30 plumes span
> Mexico / Iraq / Algeria / Russia / Turkmenistan / etc.), different
> temporal coverage (2022 vs 2016-2017 training data). Script:
> `scripts/eval_methane_hyperspectral_emit_v002.py`.
>
> | Metric | In-distribution (AVIRIS-NG val) | Cross-instrument (EMIT V002) |
> |---|---|---|
> | F1 | 0.9943 | **0.6220** |
> | Precision | 0.9920 | **1.0000** |
> | Recall | 0.9966 | **0.4514** |
> | IoU | — | 0.4514 |
> | Plumes detected ≥1 px | (val) | **30/30 (100%)** |
>
> **Cross-instrument bias toward plume cores.** The CNN finds plume
> CORES with perfect precision (FP=0 across all 30 plumes pooled) but
> identifies only ~45% of EMIT-defined plume EXTENT. Likely cause:
> sensitivity-profile mismatch between retrieval algorithms.
> AVIRIS-NG matched-filter (Thompson 2015) at ~3-10m resolution with
> 200-ppm·m threshold-derived supervised label vs EMIT retrieval at
> 60m satellite resolution which extends further into low-concentration
> plume edges. The CNN learned AVIRIS-NG sensitivity → identifies
> cores, underestimates extent on EMIT data.
>
> **Both metrics belong here.** The in-distribution F1=0.99 is the
> optimistic ceiling (data drawn from training distribution); the
> cross-instrument F1=0.62 is the realistic floor for "fundamentally
> different sensor + retrieval algorithm". Real customer deployments
> fall somewhere between depending on operator sensor + retrieval +
> task definition. Both numbers are diagnostic per the platform's
> "no fabricated metrics + honest scope" discipline.
>
> Full per-plume metrics: `ml/training/oil_gas/methane/checkpoints/eval_emit_v002_held_out.json`.
>
> ### Diagnostic checkpoint paths
>
> - `ml/training/oil_gas/methane/checkpoints/hyperspectral_plume_detector-0.2.0-candidate.pt` (~530 KB, the promoted CNN)
> - `ml/training/oil_gas/methane/checkpoints/hyperspectral_plume_detector-0.2.0a-baseline.pt` (~5 KB, the learned-threshold MLP baseline)
> - `ml/training/oil_gas/methane/checkpoints/training_run_hyperspectral_aviris_ng_california.json` (full run summary including per-epoch metrics + comparison matrix + promotion-rule verdict + corpus provenance)
> - The rule-based scaffold's `HyperspectralPlumeDetector` class is preserved at
>   `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py`
>   for diagnostic comparison.

---

## Intended use

Per-pixel methane plume mask prediction on hyperspectral column-density
maps. The 0.2.0-candidate head is a 130K-param CNN (per ADR-0010 (a))
trained on AVIRIS-NG California (per ADR-0011) — see the real-data
training run section above for current canonical metrics. Emits one
`MethaneDetection` per connected component above the area floor.

Primary use cases:

- Large-area aerial surveys (wide swath, single-pass coverage).
- Background mapping for area sources (landfills, abandoned wells).
- Cross-validation against OGI / TDLAS detections at the same site.

> **Predecessor era (pre-0.2.0)**: the original `0.1.0-scaffold` body
> was rule-based `median + MAD` z-score thresholding with parameters
> `config.HYPERSPECTRAL_Z_THRESHOLD` / `config.HYPERSPECTRAL_MIN_PIXELS`.
> The rule-based class is preserved on disk for diagnostic comparison
> at `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py`
> but is no longer the operational head.

## Out-of-scope use

- Ground-level / handheld leak detection (the retrieval assumes a top-down
  optical path with documented solar / view geometry).
- Real-time detection: the retrieval upstream is too compute-heavy for
  on-aircraft inference at full swath; this detector is post-flight only.
- Anything that needs leak rate without `geo/` providing per-pixel ground
  area. `estimated_leak_rate_kg_hr` is intentionally `None` here.

## Training data

**AVIRIS-NG California 2016-2017** (per ADR-0011, supersedes withdrawn
ADR-0009 Stanford). DOI `10.3334/ORNLDAAC/1727`; Thorpe et al. 2019;
distributed via ORNL DAAC; CC0 via NASA Earth Science Data Policy default.

Corpus: 100 flight lines (90 train / 10 val per-flight split) → 87,068
train + 10,000 val tiles at 64×64 px single-channel column density
(ppm·m). See top-of-card "Training-run summary" for full provenance.

## Eval data

- **In-distribution**: 10 held-out AVIRIS-NG flights from the same 100-
  flight corpus (per-flight partition prevents tile leakage). F1=0.9943.
- **Cross-instrument**: NASA EMIT V002 (DOI `10.5067/EMIT/EMITL2BCH4PLM.002`)
  — 30 globally-distributed plume complexes, satellite ISS sensor, 2022
  retrieval. F1=0.6220 (see top-of-card cross-instrument table for full).

## Metrics

See top-of-card "Real-data training run" section + "Cross-instrument
held-out evaluation" section for the canonical real-data metrics.
Summary table:

| Sensor       | Metric | Value | Notes |
|--------------|--------|-------|-------|
| Hyperspectral | val F1 (in-distribution) | 0.9943 | AVIRIS-NG per-flight held-out; epoch 8 best |
| Hyperspectral | val precision | 0.9920 | AVIRIS-NG per-flight |
| Hyperspectral | val recall | 0.9966 | AVIRIS-NG per-flight |
| Hyperspectral | reachable buckets | 3/3 | all emission scales detected |
| Hyperspectral | EMIT V002 F1 | 0.6220 | cross-instrument; 30/30 plumes detected ≥1 px |
| Hyperspectral | EMIT V002 precision | 1.0000 | zero false positives across pooled plumes |
| Hyperspectral | EMIT V002 recall | 0.4514 | extent underestimation per sensitivity-profile mismatch |

## Known failure modes

- **Water-vapour cross-talk**: methane SWIR absorption features overlap
  partially with water-vapour bands; humid conditions inflate apparent column
  density. Retrieval upstream is supposed to correct for this but residual
  cross-talk shows up as broad low-z false positives.
- **Low SNR over dark targets**: dark surfaces (wet asphalt, fresh burn
  scars, deep water) reflect very little SWIR; the retrieval noise floor
  rises and the z-score is unstable. The `binary_opening` step partially
  mitigates this but cannot recover information that was never measured.
- **BRDF effects on slanted surfaces**: bidirectional reflectance variation
  on south-facing slopes near solar noon mimics column-density structure.
  Flag suspect detections with topographic context downstream.

## Regulatory note

Hyperspectral methane retrievals are accepted as supporting evidence under
EPA OOOOb 40 CFR 60.5371b for super-emitter quantification when paired
with retrieval provenance (wavelength calibration ID, RMSE in nm, retrieval
algorithm version). The contract enforces those fields; this detector
preserves them verbatim.

EPA's third-party notifier certification process (40 CFR 60.5371b(b))
requires the notification to include the quantified emission rate AND
associated 1-σ uncertainty bounds. Hyperspectral retrievals that have
been peer-reviewed and validated against controlled-release data
(Stanford METEC, Carbon Mapper) are the most common acceptable pathway;
unvalidated retrievals are NOT acceptable.

**Consequences of false negatives**: aerial hyperspectral is the highest-
coverage modality and is the most likely to catch super-emitter events
at orphaned / abandoned wells where ground LDAR is impractical. A miss
here is unlikely to be recovered by any other modality on the platform.

**Consequences of false positives**: each false-positive plume triggers
a ground-confirmation OGI pass; cost is bounded but non-trivial because
hyperspectral surveys are typically remote / wide-area and confirmation
requires crew mobilisation.

`-scaffold`-staged detections are blocked from customer-facing deliverables
by `tnv/methane.py`. Promotion follows the same gate as the other heads
(METEC eval + compliance sign-off + ADR).

## Maintainer / contact

TODO — assign before first non-scaffold release.
