# Model card: `hotspot_unet`

Model version (current stage): **`hotspot_unet-0.4.0-candidate`**

> ## 0.4.0 — train/serve fix + the first MODULE-LEVEL evaluation (2026-07-16)
>
> **Read this before any number lower down the card.** Everything below 0.4.0 is a
> **pixel-level** metric computed through the **trainer's** input transform. The
> product consumes neither: `detect.py` crops each module and asks one question —
> *does this module have a defect?* — and until 2026-07-16 the trainer and
> `predict()` did not even apply the same normalisation.
>
> **The train/serve mismatch (fixed).** `hotspot_train.py` fed `image - image.mean()`
> beneath a comment claiming it matched `predict()`; `predict()` computed
> `(x - median) / (1.4826*MAD)` — a different centre AND a per-chip rescale. Both now
> call one function, `HotspotUNet.normalise`, and tests
> (`tests/test_hotspot_train_serve_parity.py`) fail if they ever diverge again.
> Consequence for this card: **every 0.2.0 metric below was measured through a
> pipeline production never ran.** Its headline "Pixel F1 0.7341" is also
> `positive-class chips only`, i.e. blind to false positives on healthy modules by
> construction, and its "4.07% negative fp_rate" is a *pixel* rate against a
> `HOTSPOT_MIN_PIXELS = 4` module decision rule.
>
> **The honest metric — one verdict per module, measured THROUGH `predict()`**
> (`scripts/eval_solar_hotspot_module_level.py`), IRSAD held-out val, 999 modules,
> base rate 31.3%. A no-information detector that fires on everything scores
> **precision 31.3% / recall 100% / F1 47.7%** — that is the floor, printed here so
> the numbers are not read as better than they are.
>
> | model (served via `predict()`) | precision | recall | F1 | fires on healthy |
> |---|---|---|---|---|
> | 0.2.0 (archived) | 58.6% | 49.8% | 53.9% | 16.0% |
> | **0.4.0 candidate (epoch 0)** | **58.8%** | **73.8%** | **65.4%** | 23.6% |
>
> **What the fix bought: +24 points of recall at unchanged precision** (F1 +11.5).
> It did not raise the precision ceiling — ~59% is where both models sit. Every
> other flagged module is still healthy; this is **not yet a customer-facing
> detector**, and `-prod` remains gated on the Permian gold set.
>
> **Candidate = epoch 0, chosen by module-level precision, NOT `val_loss`.** The
> loss is focal-Tversky (α=0.7/β=0.3), which prices a false negative ~2.3× a false
> positive, so "lowest val_loss" is the *least precise* epoch. It would have picked
> epoch 6 (50.5% precision) over epoch 0 (58.8%) at the same F1. F1 is near-flat
> across all 8 epochs (64.8–65.4%) — they sit on one precision/recall frontier — so
> selection is a **precision/recall preference**, and O&M pays for precision (a truck
> roll to a healthy module is wasted money). Frontier:
>
> | epoch | precision | recall | F1 |
> |---|---|---|---|
> | **0 (selected)** | **58.8%** | 73.8% | 65.4% |
> | 1 | 53.1% | 84.0% | 65.1% |
> | 2 | 46.5% | 92.0% | 61.8% |
> | 3 | 51.9% | 88.5% | 65.4% |
> | 4–5 | ~51% | ~89% | ~65% |
> | 6 (val_loss pick) | 50.5% | 90.4% | 64.8% |
> | 7 | 51.5% | 88.8% | 65.2% |
>
> **Scope, unchanged and load-bearing:** IRSAD is one corpus from one team (Raptor
> Maps), so this is cross-sample *within-corpus*, NOT held-out-site. It says nothing
> about **Permian**, which is out-of-distribution and unlabelled — its 58% flag rate
> is still unexplained and the **gold set is the blocker**. 0.4.0 is not reproducible
> as 0.2.0 and vice versa (the transform changed); 0.2.0 is retained on disk as
> lineage. See `docs/scoping/crop-to-module-arc-2026-07-15.md`.

---

## Historical: 0.2.0 metrics (pixel-level, trainer-transform — see caveat above)

> ## Cross-team distributional held-out — Mendeley 82vzccxb6y (2026-05-26)
>
> Per ADR-0012's first-Stage-2-adoption analysis, evaluated `hotspot_unet-0.2.0-candidate`
> against **Mendeley Data 82vzccxb6y** (Pruthviraj et al., Tshwane / Indian solar field;
> CC-BY 4.0 verbatim verified on host page 2026-05-26). Script:
> `scripts/eval_solar_hotspot_mendeley_pruthviraj.py`.
>
> **Phase A finding** (carries forward as the 63rd audit-doc follow-up's load-bearing
> caveat): the archive ships 277 chronological thermal aerial frames + per-date hourly
> irradiance CSVs but **NO per-frame defect-location annotations**. The defect
> descriptions exist in the Pruthviraj et al. paper, not in the public data archive.
> Per the platform's no-fabricated-metrics discipline, **this eval is qualitative-
> distributional**, NOT supervised-F1 — UNLIKE the methane EMIT V002 (57th follow-up),
> agriculture GWHD train.csv (58th), solar IRSAD cross-sample (59th), or substation
> test.zip (60th) cross-distribution held-outs which all had ground-truth labels.
>
> ### Cross-team distributional result
>
> | Metric | Mendeley 82vzccxb6y (cross-team) | IRSAD val (in-distribution reference) |
> |---|---|---|
> | n frames | 277 | 14,999 chips |
> | Frames with ≥1 predicted plume pixel | **100% (277/277)** | varies by class |
> | Median predicted plume area per frame | **21,413 pixels** (~33% of 256×256) | ~2,670 pixels on negative-class chips |
> | Mean predicted plume fraction | **31% of frame** | 4.07% on negative-class chips |
>
> **The IRSAD-trained head OVERPREDICTS plume by ~8× on Mendeley imagery.** Likely cause:
> the **chip-vs-ortho distribution-shift** documented in "Known failure modes" below —
> IRSAD chips are single-module crops; Mendeley frames are wide-aerial multi-module
> field views. The 59th-follow-up class-semantic finding ("model treats thermal
> heterogeneity as plume") manifests **even more strongly on multi-module imagery**
> because there are many more thermally-distinct regions per frame to trigger
> predictions.
>
> **Per-date trend** (sorted chronologically): median predicted-plume-area is
> reasonably stable across the 7 dates (8.8K-23K pixels; June 2018 → January 2019);
> no strong "failures developing over time" signal. Input pseudo-°C means are also
> stable (32-37°C across dates) — atmospheric conditions don't dominate the
> prediction-area trend.
>
> ### Honest interpretation
>
> 1. **Not degenerate**: model still produces spatially-organized predictions (no
>    predict-zero-everywhere or predict-everywhere-uniformly collapse).
> 2. **But cross-team transfer is OVERPREDICTION-biased**: 8× the IRSAD val negative-
>    class FP rate is materially worse than expected. The trained head is overfit to
>    IRSAD's single-module-crop input distribution.
> 3. **Quantifies a previously-documented limitation**: the model card's "Known failure
>    modes" section already noted the chip-vs-ortho distribution-shift caveat; this
>    eval converts that caveat from theoretical to measured.
> 4. **NOT a basis for `-shadow` advancement**: confirms the head stays at `-candidate`.
> 5. **Stage 2 architecture revision becomes more urgent**: ADR-0012 flagged class-
>    aware mask synthesis as the paired cv-ml workstream. This Mendeley eval surfaces
>    additional evidence that the limitation is operational, not academic.
>
> ### What this eval CANNOT say
>
> - **No F1 / precision / recall numbers**, because there are no ground-truth defect
>   masks to compare against. The 8× overprediction figure compares against IRSAD's
>   negative-class FP rate as the closest available reference, but Mendeley imagery
>   contains some real plumes (per the paper title "PV images failures"), so the
>   model's 100% positive-prediction rate isn't necessarily 100% false. Some
>   predictions are likely correct; we just can't quantify which.
> - **No per-defect-class breakdown** (no labels).
>
> ### PVMD Cand 3 deferred (Mendeley API folder-traversal blocker)
>
> ADR-0012 also enumerated Mendeley `5ssmfpgrpc` / PVMD (CC-BY 4.0 verified; 1,000
> module-level lab images across 3 subfolders) as the paired Stage 2 cross-team
> candidate. **Phase A on 2026-05-26 surfaced that Mendeley's REST API does NOT
> expose folder traversal for multi-folder datasets** (the `/folders` endpoint
> returns 404; archive download URL returns HTML for the React-app page, not a zip).
> PVMD is therefore **deferred** as a Phase A access blocker — same pattern as the
> Roboflow rejection (61st follow-up) but the cause is access mechanism (operator
> browser interaction required), not license. PVMD would unblock with either:
> (a) operator manually downloading via the Mendeley React app and pasting the
> zip path, OR (b) a separate Mendeley-API authentication path.
>
> Full per-frame predictions + per-date stats: `ml/training/solar/thermal/checkpoints/eval_mendeley_pruthviraj.json`.

---

> ## Cross-sample IRSAD held-out evaluation (2026-05-25)
>
> The platform's IRSAD adapter (`scripts/adapt_irsad_to_npz.py`) used a
> stratified subset of **5,001 of IRSAD's 20,000 images** (~25%; seed=42),
> per `ml/training/solar/thermal/data/irsad_v1/MANIFEST.json`. The
> remaining **14,999 IRSAD images are UNUSED by training** — a clean
> cross-sample held-out within the same single-team corpus.
>
> Script: `scripts/eval_solar_hotspot_irsad_held_out.py`.
>
> | Metric | Value |
> |---|---|
> | Held-out images | 14,999 |
> | **Pixel F1 (positive-class chips only)** | **0.7341** |
> | Pixel precision (positive-class) | 0.6694 |
> | Pixel recall (positive-class) | 0.8127 |
> | **Negative-class FP rate** | **4.07%** of pixels on Negative-class chips predicted as plume |
> | Per-class F1 range | 0.5343 (Hot-Spot) → 0.8141 (Cracking) |
>
> **Class-semantic finding (honest scope)**: the supervised mask was
> synthesized via robust z-score thresholding on positive-class chips
> (per the IRSAD adapter's `_synthesise_mask`) and zero-mask for
> negative-class chips. **At inference the CNN can't distinguish
> *positive* defects (Cell/Cracking/Diode/Hot-Spot) from *negative*
> thermal heterogeneity (Offline-Module = whole module heated;
> Shadowing; Soiling; Vegetation)** — both look like thermal-distinct
> regions in the input. The 4% false-positive rate on Negative-class
> chips reflects this: the CNN sees "thermally distinct" and labels
> it as anomaly, regardless of whether IRSAD's class taxonomy considers
> it a defect.
>
> Per-positive-class F1 trend matches difficulty:
> - **Cracking** (F1 0.81): most spatially distinct (long lines)
> - **Cell-Multi** (F1 0.77), **Cell** (F1 0.72), **Diode** (F1 0.71)
> - **Hot-Spot-Multi** (F1 0.62), **Diode-Multi** (F1 0.57)
> - **Hot-Spot** (F1 0.53): hardest — looks like Offline-Module
>   visually
>
> **Honest scope on held-out type**: this is a cross-sample held-out
> within the SAME corpus, NOT a cross-team test. IRSAD is from a
> single source (Raptor Maps / Bommert et al. 2020). A stronger
> held-out would require a non-IRSAD solar hotspot dataset (different
> team / drone fleet / site). Such datasets exist but are not
> currently enumerated under a Stage-1-selection ADR analogous to
> ADR-0005/0008 — solar's ADR-0001 predates the framework-vs-selection
> ADR split. **Same-strength** as substation's `test.zip` held-out
> (60th audit-doc follow-up); **WEAKER** than methane's cross-instrument
> EMIT V002 (57th follow-up) or agriculture's cross-team train.csv +
> val.csv (58th follow-up).
>
> **Stage stays at `-candidate`.** The cv-ml hard rule's "different
> SITE than training" is satisfied at the per-sample level but not at
> the team / source level. `-shadow` advancement remains gated on a
> customer-site benchmark.
>
> Full per-class metrics: `ml/training/solar/thermal/checkpoints/eval_irsad_held_out.json`.

---


| Version | Stage | Training data | Available |
|---|---|---|---|
| 0.2.0 | candidate | `irsad_v1` (IRSAD adapted to per-pixel masks) | `ml/training/solar/thermal/checkpoints/hotspot_unet-0.2.0-candidate.pt` (default for `from_pretrained()`) |
| 0.1.0 | candidate | `synthetic_v1` (procedurally-generated) | `ml/training/solar/thermal/checkpoints/hotspot_unet-0.1.0-candidate.pt` (pass `weights_path=` to load explicitly) |

> ## ⚠ Still NOT production-ready — read before any deployment decision
>
> The 0.2.0 checkpoint has seen real PV thermal data (IRSAD chips), but:
>
> - **Per-pixel masks are weakly supervised** — synthesised from each chip's
>   own thermal intensity distribution (`median + 1.5 × 1.4826 × MAD` +
>   2×2 binary opening; flat-chip fallback = top-decile threshold). They
>   are **not** hand-annotated. The model's fine-grained spatial accuracy
>   is bounded by how well that threshold isolates the actual warm region.
> - **IRSAD val is a held-out subset of the same Raptor Maps fleet**, not a
>   held-out **site**. The `-shadow` promotion criterion below explicitly
>   says "held-out-site evaluation" — that means a flight from a customer
>   site or a third-party benchmark not in the training distribution. We
>   do not have that, so the stage stays `-candidate`.
> - **Customer-site flight evaluation is required for `-shadow`** and
>   **shadow-mode evidence is required for `-prod`**. The downstream
>   publishability gate in `tnv/detect.py` continues to refuse to surface
>   any non-`-prod` records to customer deliverables.
> - IRSAD chips are **non-radiometric** (normalised intensity, not absolute
>   °C). Our adapter remaps uint8 [0,255] → [10°C, 50°C] so the model's
>   internals see distribution-like inputs, but `delta_t_c` values emitted
>   from this checkpoint are **not** physically calibrated to real degrees.

## Intended use

Per-pixel segmentation of thermal hotspots on solar PV modules, consuming
the calibrated `(H, W)` float32 °C arrays emitted by
`thermography.extract.solar` (both `rjpeg_frame` and `validated_ortho`
sources). Emits `SolarDetection` polygons in WGS84 with per-detection
signed `delta_t_c` (peak minus local panel baseline), `confidence`, and a
coarse `pattern_hint` (`"single_cell"` vs `"hotspot_cluster"`) that the
`pattern_classifier` head refines in a second stage.

Primary use cases:

- Routine PV O&M thermal inspections (string-level + cell-level defects).
- Feeding the `tnv/classify.py` IEC TS 62446-3 severity classifier and
  the `tnv/production_loss.py` + `tnv/punchlist.py` exporters.
- Warranty-evidence packages for module replacement.

## Out-of-scope use

- IEC TS 62446-3 severity classification — that is single-sourced in
  `tnv/classify.py` keyed off `config/iec_thresholds.toml`. This head only
  emits `delta_t_c` + `pattern_hint`.
- Production-loss estimation — that lives in `tnv/production_loss.py`.
- Soiling detection — that is `soiling_detector.py`'s job (different
  spatial signature: broad and low-magnitude vs sharp and local).
- RGB-only defect detection (cell cracks, snail trails, delamination) —
  separate model under `ml.inference.solar.rgb` (not shipped).
- Inspections under conditions that violate IEC TS 62446-3 §6.2
  (irradiance < 600 W/m², wind > 4 m/s, sun elevation < 30°). The
  upstream extraction quality flags will block those at the orchestrator.
- **Any quantitative regulatory or warranty reporting at the current
  `-candidate` stage.** Customer-site validation is the prerequisite for
  `-shadow`; shadow-mode evidence is the prerequisite for `-prod`.

## Training data

### 0.2.0 (current default) — `irsad_v1`

**Source**: NREL/Raptor Maps **InfraRed Solar Module Anomaly Dataset (IRSAD)**.

| Property | Value |
|---|---|
| Repo / license          | `github.com/RaptorMaps/InfraredSolarModules` (MIT) |
| Citation                | Bommert et al., ICLR 2020 AI for Earth Sciences workshop |
| Native format           | 20,000 grayscale chips at 24×40 px, 12-class metadata json |
| Subset used             | 5,001 chips stratified by class (≈25% of dataset) |
| Train / val             | 4,002 train / 999 val (also stratified by class) |
| Adapter                 | `scripts/adapt_irsad_to_npz.py` |
| ADR                     | `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md` |
| Class → binary mapping  | **Positive** (warm region): `Hot-Spot`, `Hot-Spot-Multi`, `Cell`, `Cell-Multi`, `Diode`, `Diode-Multi`, `Cracking`. **Negative** (no warm region): `No-Anomaly`, `Shadowing`, `Soiling`, `Vegetation`, `Offline-Module`. |
| Mask synthesis          | Weak-label: `median + 1.5 × 1.4826 × MAD` + 2×2 opening; top-decile fallback for flat chips |
| Resize                  | PIL bilinear (image) / nearest (mask); 40×24 → 256×256 (~1.067× horizontal stretch) |
| Intensity remap         | uint8 [0,255] → degC-like [10.0, 50.0]; **non-radiometric** |

Train-split per-class counts:
- **Positive**: Cell 375 / Cell-Multi 258 / Diode 300 / Diode-Multi 35 / Cracking 188 / Hot-Spot 50 / Hot-Spot-Multi 50
- **Negative**: No-Anomaly 2000 / Vegetation 328 / Shadowing 211 / Offline-Module 166 / Soiling 41

Val split mirrors these proportions; 31.3% of val tiles have a non-empty
mask (real-data positive rate after class mapping).

### 0.1.0 (earlier) — `synthetic_v1`

Procedurally-generated tiles (`scripts/generate_solar_hotspot_synthetic_dataset.py`,
seed=42). 1000 train + 200 val tiles at 256×256, with a synthetic 12×12
panel grid baked in and five hand-designed defect patterns. Useful for
pipeline validation only. Replaced as the default in favour of 0.2.0;
checkpoint still on disk for regression comparison.

### Pending — production data plan

The path to `-shadow` requires a held-out **site** (not just a held-out
subset of the same fleet). Options:

- **Customer field captures with operator-drawn polygons** — large but
  noisy; would require label-noise-aware training.
- **Synthetic + IRSAD pretrain → customer-site fine-tune** — two-stage
  recipe; a future ADR will document if/when this is adopted.

## Eval data

**Current**: IRSAD `val` split (999 chips, 31.3% positive). Same
distribution as train; held out at adapter time. Documented in the
adapter's `MANIFEST.json`.

**Long-term benchmark target**: a customer-site flight that the model has
not seen. The harness at `ml/eval/solar/thermal/evaluate.py` is the only
sanctioned way to populate any future row in the metrics table; do not
paste numbers from anywhere else.

## Metrics

> Both rows are from val splits that mirror their training distribution.
> Neither row constitutes "held-out-site" evaluation; both are
> "held-out-subset" of the same data source. Customer-site numbers are
> the missing row.

| Version | Eval split | Pixel precision | Pixel recall | Pixel F1 | Pixel IoU | val_loss |
|---|---|---|---|---|---|---|
| 0.2.0 (irsad_v1) | IRSAD val (999 chips) | **0.393** | **0.818** | **0.531** | **0.361** | 0.7933 |
| 0.1.0 (synthetic_v1) | synthetic_v1 val (200 tiles) | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.2820 |

**Reading the gap**: synthetic_v1's 1.0 / 1.0 is the easy upper bound
(saturated on the easy distribution). IRSAD's 0.53 F1 is what real-data
weak supervision actually looks like — high recall (0.82) with moderate
precision (0.39); the model catches most of the visible warm pixels but
also flags many cool background pixels as warm. The precision gap is the
honest cost of (a) noisy weak labels, (b) intensity remap rather than
true radiometric calibration, and (c) aggressive synthetic-to-IRSAD
distribution shift on a model trained from random init.

IRSAD training loss curve (per-epoch val):

| Epoch | train_loss | val_loss | prec | recall | F1 | IoU | LR |
|---|---|---|---|---|---|---|---|
| 0 | 0.8453 | 0.8257 | 0.173 | 0.910 | 0.290 | 0.170 | 9.62e-04 |
| 1 | 0.8161 | 0.8154 | 0.306 | 0.789 | 0.441 | 0.283 | 8.54e-04 |
| 2 | 0.8096 | 0.8086 | 0.272 | 0.861 | 0.413 | 0.261 | 6.91e-04 |
| 3 | 0.8097 | 0.8097 | 0.289 | 0.849 | 0.431 | 0.275 | 5.00e-04 |
| 4 | 0.8035 | 0.7999 | 0.333 | 0.830 | 0.476 | 0.312 | 3.09e-04 |
| 5 | 0.8019 | 0.7934 | 0.380 | 0.829 | 0.521 | 0.352 | 1.46e-04 |
| 6 | 0.7981 | 0.7941 | 0.392 | 0.814 | 0.529 | 0.359 | 3.81e-05 |
| 7 | 0.7963 | **0.7933** ⭐ | 0.393 | 0.818 | **0.531** | **0.361** | 0.00e+00 |

Smoke check on the loaded 0.2.0 candidate (20×60 warm rectangle on a
30°C background with N(0,0.5) noise, mean-subtracted):

| Check | 0.2.0 (IRSAD) | 0.1.0 (synthetic) |
|---|---|---|
| Predicted positive pixels | 2,856 | 400 |
| Inside the 20×60 = 1200-px GT box | 1,200 / 1,200 | 400 / 400 (smaller hot patch used in synthetic smoke) |
| False positives outside | 1,656 | 0 |
| Peak sigmoid prob | 1.0000 | 1.0000 |

The 0.2.0 model's false-positive rate on a clean synthetic input is the
expected cost of its real-data training distribution: IRSAD chips have
sensor-noise floors and the weak masks are noisy, so the model has
learned to flag uncertain warm pixels rather than only the brightest.
This is honest distribution evidence, not a regression.

### Training environment (0.2.0 / IRSAD)

| Property | Value |
|---|---|
| Architecture                 | `HotspotUNet(base_channels=32, in_channels=1)` — 4-stage U-Net |
| Loss                         | focal-tversky (α=0.7, β=0.3, γ=0.75) |
| Optimiser                    | AdamW (lr=1e-3, weight_decay=1e-4) |
| LR schedule                  | CosineAnnealingLR over 8 epochs |
| Batch size                   | 4 |
| Epochs                       | 8 |
| Device                       | CPU |
| Mixed precision              | Off (CPU-only run) |
| Wall-clock                   | ~66 minutes (8 × ~8:15 / epoch) |
| Init                         | Random — NOT from the 0.1.0 synthetic checkpoint (clean lineage) |
| Reproducibility seeds        | torch=42, numpy=42, dataset/adapter=42 |
| Run summary                  | `ml/training/solar/thermal/checkpoints/training_run_irsad.json` |
| Checkpoint                   | `ml/training/solar/thermal/checkpoints/hotspot_unet-0.2.0-candidate.pt` |

## Known failure modes

- **Weak-label ceiling.** The training masks for positive chips are
  threshold-derived, not hand-annotated. Hot-Spot-class chips with subtle
  defects get a top-decile fallback mask (which marks arbitrary pixels as
  positive); high-contrast chips get tight masks. The model has learned
  whatever pattern those weak masks encoded — sometimes useful, sometimes
  not. A hand-annotated eval set is the proper way to measure the
  ceiling.
- **Synthetic-to-real distribution shift was confirmed substantial.** The
  IRSAD-trained model's behaviour on synthetic test inputs differs
  markedly from the synthetic-trained model on the same inputs (see
  smoke-check table above). Real customer ortho captures are
  out-of-distribution for the IRSAD-trained model too — IRSAD chips are
  isolated module crops, not stitched orthos with multiple modules,
  ground reflections, panel boundaries, etc.
- **Non-radiometric intensity.** IRSAD chips are normalised intensity;
  the adapter's remap to [10°C, 50°C] is not physically calibrated.
  `delta_t_c` values emitted from this checkpoint are NOT true degrees
  Celsius — they reflect the remap, not the actual ΔT a calibrated thermal
  camera would measure on a real module.
- **Aspect-ratio stretch.** 24:40 → 256:256 is a ~1.067× horizontal
  stretch. Acceptable for training-from-random-init but a customer-site
  fine-tune should use native aspect.
- **Low irradiance hiding signal.** Below ~600 W/m² the string current is
  too low for hotspot ΔT to develop. IEC TS 62446-3 §6.2 hard floor.
  Upstream quality gates block these missions; if one slips through,
  expect both false negatives (real defects too cool to see) and false
  positives (residual sensor noise crossing thresholds with no real
  thermal contrast).
- **Wind cooling masking hotspots.** Sustained wind > 4 m/s convects heat
  away from defective cells faster than they can self-heat, washing out
  ΔT. The IEC §6.2 4-m/s ceiling is the operational limit.
- **RTK loss breaking `module_id` lookup.** When the upstream `rtk_lost`
  quality flag is raised, the panel-grid reverse-geocode can drift by
  metres and assign a hotspot to its neighbour. The detection itself is
  still valid; only the addressing is degraded. Downstream punch-lists
  flag `address="(unaddressed)"` for these.
- **Hot soil ground reflection at panel edges.** South-facing modules with
  bright dry soil under them can show a warm halo at the lower edge that
  the model latches onto. The pattern classifier's "linear" override
  helps but does not eliminate this. Cross-check against RGB ortho.
- **Bypass-diode signatures.** A 1/3 or 2/3 sub-string ΔT of 15-30°C
  looks like a giant "single-cell" cluster to a per-pixel head; the
  `pattern_classifier` refinement step is the disambiguator and must run.
- **Reflection artifacts.** Specular reflections of the sky or other
  modules can produce localised cool/hot spots that change with view
  angle. Detected via `angle_dependent` cross-frame check (not yet
  implemented at this layer); for now, surface them and let the IEC
  classifier route them through `reflection_artifact`.

## Regulatory note

Solar PV thermal inspection results back **asset O&M decisions** (module
replacement, warranty claims, production-loss accounting) under
**IEC TS 62446-3:2017** (Outdoor infrared thermography of PV modules
and plants) and **IEC 62446-1:2016+AMD1:2018** (Grid-connected systems —
Documentation, commissioning tests and inspection). A missed defect has
a financial cost to the asset owner — multi-year underproduction,
warranty windows that close unclaimed (most module manufacturers cap
performance-warranty claims at 25 years and require defect documentation
within a stated window) — but is **not** a regulator-reportable event in
most U.S. jurisdictions (unlike methane). Severity tier assignment is
owned by `tnv/classify.py` keyed off `config/iec_thresholds.toml`; this
head only contributes the `delta_t_c` field it depends on.

Acquisition conditions (IEC TS 62446-3 §6.2): irradiance > 600 W/m²,
current > 30% Isc, wind ≤ 28 km/h (~7.8 m/s; the platform tightens to
4 m/s for quantitative cell-level work), cloud cover < 2 octas, sun
elevation > 30°. The upstream extraction quality flags enforce these.

**Cross-reference**: **IEA PVPS Task 13 Report T13-10** ("Review on
infrared and electroluminescence imaging for PV field applications",
2018) is the practitioner reference behind several of the platform's
tighter operational thresholds; it is non-binding but is widely
referenced in utility-side warranty contracts as the "industry good
practice" benchmark.

**Data-classification context**: PV thermal imagery is generally
operator-confidential (not regulator-classified). Tenant isolation is
the binding control; the platform does NOT auto-publish detections to
any external registry. IRSAD itself is publicly licensed (MIT) so its
inclusion in training does not affect the privacy story for customer
captures.

The version-stage suffix is enforced downstream: `tnv/detect.py`
refuses to surface any non-`-prod` detection in customer-facing
deliverables. When a detection carries a refinement-combined version
string (`"<orig>+refine:<ref>"`), the gate splits on `"+"` and checks
each component (originating head AND refiner) — confirmed by the solar
M1 review fix.

## Stage promotion criteria

Stages: `scaffold` → `candidate` → `shadow` → `prod`.

| To | Criteria | Status |
|---|---|---|
| `candidate` | Training pipeline composes end-to-end. Loadable via `from_pretrained()`. Synthetic-data validation acceptable. | ✓ 0.1.0 (synthetic) and 0.2.0 (IRSAD) both qualify. |
| `shadow` | Real-data training on a documented dataset (e.g. IRSAD). **Held-out-SITE evaluation** passing thresholds committed to `ml/eval/solar/thermal/<date>/`. ADR under `docs/adr/` documenting dataset choice + license. | **Pending**. IRSAD val is held-out-SUBSET of the same Raptor Maps fleet; the "site" word in the criterion is literal — a different site, customer flight, or independent benchmark is required. ADR exists at `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md`. |
| `prod` | Shadow-mode evidence over ≥1 customer-site flight where the model's output is logged but not surfaced; cross-check with `thermography` agent on the ΔT-extraction-to-detection handoff (specifically: that local-baseline computation does not regress on multi-string captures); compliance sign-off on customer questionnaire alignment. | Blocked on `-shadow`. |

**Concrete path forward**:

1. Acquire a small held-out customer-site capture (or use an independent
   benchmark not in IRSAD's fleet).
2. Run inference with the 0.2.0 checkpoint, log detections.
3. Hand-annotate the inference outputs against the imagery (or use any
   accompanying labels). Commit the eval to
   `ml/eval/solar/thermal/<date>/`.
4. If F1 on the held-out site beats some operationally-meaningful
   threshold (the value should itself be decided in an ADR documenting
   what "passing" means for `-shadow` — likely F1 ≥ 0.50 with
   recall ≥ 0.70 as a defensible first cut), promote to `-shadow` and
   begin shadow-mode logging on customer pipelines.
5. After ≥1 quarter of shadow-mode evidence with no critical regressions,
   promote to `-prod` per the criteria above.

## Stage 2 architecture revision (v0.3.0a — NOT promoted)

Per ADR-0012 §Decision cv-ml Option 1c and the 64th audit-doc follow-up
(2026-05-26), the platform attempted a **class-aware mask synthesis +
auxiliary head** architecture revision to address the 59th + 63rd
follow-ups' class-semantic FP-rate finding (4.07% IRSAD val FP on
negative-class chips; ~8× overprediction on Mendeley cross-team aerial).

**Architecture change** (`ml/inference/solar/thermal/models/hotspot_unet.py`):
- `HotspotUNet.__init__` gained `enable_aux_head: bool = False` (default
  preserves v0.2.0 behavior).
- When enabled, a parallel `nn.Conv2d(c1, 1, 1)` aux head produces
  `aux_logits` at full resolution.
- `forward()` returns `{"mask_logits", "confidence", "aux_logits"}`.

**Data adaptation** (`scripts/adapt_irsad_to_npz_class_aware.py`):
- Same seed=42 + same `_stratified_subset` helper as irsad_v1, but the
  class-aware adapter calls it with `n_target=5001` vs irsad_v1's
  `n_target=5000` (a copy-from-MANIFEST miscount; recorded as 65th-
  follow-up M1). Empirically the train/val partition diverges by 1-2
  chips per class. The held-out EVAL complement is reconstructed from
  `_stratified_subset(meta, 5001, 42)` and matches the class-aware
  adapter's selection; v030 eval is internally consistent. The pre-
  existing v020 eval (59th follow-up) also reconstructs n_target=5001
  rather than the n_target=5000 actually used during irsad_v1
  training, so a small fraction of "held-out" chips in the 59th
  follow-up's metrics were technically in-training (~0.04% based on
  per-class rounding deltas). Tracked as 65th-follow-up m4.
- Z-score mask synthesis applied uniformly to ALL chips (positive AND
  negative classes), but routed:
  - Positive-class chip → `mask_pos = z-score mask`, `mask_het = 0`.
  - Negative-class chip → `mask_pos = 0`, `mask_het = z-score mask`.
- Output to `ml/training/solar/thermal/data/irsad_class_aware_v1/`.

**Loss**: `focal_tversky(mask_logits, mask_pos) + 0.5 * focal_tversky(aux_logits, mask_het)`.

**Promotion rule (ex ante)**:
- pos_class_f1 (IRSAD-cross-sample) ≥ 0.7341 (v0.2.0 floor) — **PASSED**
- neg_class_fp_rate ≤ 0.02 (≥ 50% reduction from 0.0407) — **FAILED**

### Training run

| Field | Value |
|---|---|
| Wall clock | ~84 min (10 epochs, CPU, batch_size=16) |
| Best epoch | 7 |
| Best val pos_class_f1 | 0.7690 |
| Best val neg_class_fp_rate | 0.0428 |
| Output | `hotspot_unet-0.3.0a-diagnostic.pt` (NOT a candidate) |
| Run JSON | `training_run_irsad_class_aware.json` |

### IRSAD cross-sample held-out (full 14,999 complement)

| Metric | v0.2.0 baseline | v0.3.0a-diagnostic | Delta |
|---|---|---|---|
| Positive-class pixel F1 | 0.7341 | **0.7682** | **+0.0341 (+4.6%)** |
| Negative-class FP rate | 4.070% | 4.534% | **+0.464 pp (−11.4% relative WORSE)** |

Per-class winners: Cracking (F1 0.7891 → 0.8461), Cell-Multi (0.7918), Diode (0.7450). Per-class regressions on negative classes (No-Anomaly mean pred-positive pixels: ~2,300 — predictions are smaller than v0.2.0 in some classes but more numerous overall).

### Mendeley cross-team distributional (277 frames)

| Metric | v0.2.0 baseline (63rd) | v0.3.0a-diagnostic | Delta |
|---|---|---|---|
| Median pred fraction | 0.3267 | **0.2332** | **−0.0936 (−28.6% relative)** |
| Fraction frames with predictions | 1.0000 | 1.0000 | unchanged |
| Aux-head median fraction | n/a | 0.2587 | new — actively absorbing heterogeneity |

The aux head DOES activate on cross-team data with substantial intensity, and the main head's overprediction is reduced ~29% on out-of-distribution imagery. But the 100% frame-fire rate is unchanged, and the absolute predicted-fraction (23%) is still ~5× the IRSAD val neg-class rate.

### Honest interpretation

**The class-aware aux-head architecture is a partial improvement on out-of-distribution data but does not break the in-distribution FP floor.** Why this likely happened:

1. **The supervision signal itself doesn't separate the classes** — both `mask_pos` and `mask_het` come from the SAME z-score threshold. The model can only learn to route by recognizing the chip's visual class (which it doesn't have explicit access to during inference — only during training, via the loss routing).
2. **The aux head consumed the heterogeneity loss faithfully** (median 0.2587 fraction on Mendeley) — the structural mechanism works — but the main head still fires on the same warm pixels because the visual cues distinguishing positive from negative chips are subtle at IRSAD's 24×40 native resolution.
3. **Cross-team transfer benefit is real** (−29% median fraction) because at Mendeley's aerial frame scale, the spatial CONTEXT around heterogeneity matters more, and the aux head can pull some of that signal away from the main head.

**Path to actual class-semantic separation requires one of**:
- (a) Hand-annotated masks (manual operator effort, fundamental discipline shift).
- (b) Deeper backbone with multi-scale spatial features (architecture extension beyond aux head).
- (c) Contrastive supervision (positive vs negative chip pairs, not pixel-wise BCE/Tversky).
- (d) Class-label conditioning at inference time (would require classifier upstream — substantial pipeline change).

These are Stage 3 future-workstream options, NOT shipped in v0.3.0a.

### Stage advancement

**Head stays at `hotspot_unet-0.2.0-candidate`.** The 0.3.0a checkpoint is retained as diagnostic-only at `ml/training/solar/thermal/checkpoints/hotspot_unet-0.3.0a-diagnostic.pt` for future researchers to inspect. The `_version.py` registry is unchanged. No `-shadow` advancement claimed.

### Files added (v0.3.0a workstream)

| Path | Change |
|---|---|
| `ml/inference/solar/thermal/models/hotspot_unet.py` | `enable_aux_head` parameter + aux-head Conv2d + aux_logits return key |
| `scripts/adapt_irsad_to_npz_class_aware.py` | NEW (~245 lines) |
| `scripts/train_solar_hotspot_irsad_class_aware.py` | NEW (~260 lines) |
| `scripts/eval_solar_hotspot_irsad_held_out_v030.py` | NEW (~230 lines) |
| `scripts/eval_solar_hotspot_mendeley_pruthviraj_v030.py` | NEW (~250 lines) |
| `ml/training/solar/thermal/data/irsad_class_aware_v1/` | NEW (5,001 npz tiles; gitignored data) |
| `ml/training/solar/thermal/checkpoints/hotspot_unet-0.3.0a-diagnostic.pt` | NEW diagnostic checkpoint |
| `ml/training/solar/thermal/checkpoints/training_run_irsad_class_aware.json` | NEW |
| `ml/training/solar/thermal/checkpoints/eval_irsad_held_out_v030.json` | NEW |
| `ml/training/solar/thermal/checkpoints/eval_mendeley_pruthviraj_v030.json` | NEW |

## Maintainer / contact

TODO — assign before `-shadow` promotion.
