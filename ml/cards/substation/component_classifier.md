# Model card: `component_classifier`

Model version (current stage): **`component_classifier-0.2.0-candidate`** (promoted 2026-05-25 per ADR-0007 from the HuggingFace AndrzejDD real-data training run)

> ## Cross-split test.zip held-out evaluation (2026-05-25)
>
> The substation adoption workstream (per the 48th audit-doc follow-up)
> deliberately skipped HF AndrzejDD's `test.zip` (1,452 images / 1.8 GB
> / 40,016 bboxes). This held-out was downloaded + evaluated 2026-05-25.
> Script: `scripts/eval_substation_component_huggingface_andrzejdd_test.py`.
>
> | Metric | In-distribution (val.zip; 48th follow-up) | **Held-out (test.zip)** | Delta |
> |---|---|---|---|
> | val_top1 | 0.9768 | **0.9796** | +0.003 |
> | balanced_acc (6 covered classes) | 0.9597 | **0.9623** | +0.003 |
> | reachable_classes | 7 | 7 | — |
>
> Per-platform-class recall on test.zip mirrors in-distribution within ~1 percentage point on EVERY covered class:
>
> | Platform class | In-dist recall | Test recall | Test precision | Test support |
> |---|---|---|---|---|
> | insulator | 0.9876 | 0.9895 | 0.9891 | 23,843 |
> | disconnect_switch | 0.9759 | 0.9775 | 0.9654 | 7,639 |
> | unknown | 0.9532 | 0.9611 | 0.9703 | 3,060 |
> | ct_pt | 0.9345 | 0.9438 | 0.9571 | 2,385 |
> | arrester | 0.9449 | 0.9519 | 0.9684 | 1,706 |
> | breaker | 0.9596 | 0.9568 | 0.9686 | 903 |
> | transformer_tank | 0.9554 | 0.9542 | 0.9622 | 480 |
> | bushing | — | n/a (0 support) | — | 0 |
> | transformer_radiator | — | n/a | — | 0 |
> | conductor | — | n/a | — | 0 |
>
> **Honest finding — WEAKEST held-out of the four platform domains**.
> HF AndrzejDD's `test.zip` is a **random split of the same upload** as
> `train.zip` + `val.zip` (same uploader, same data-collection
> session, same annotation conventions, just randomly partitioned).
> The test split is essentially **in-distribution with the train+val
> splits** — NOT a meaningful cross-team test.
>
> This result CONFIRMS:
> 1. The model isn't overfit to the train+val random split (test
>    metrics ≈ val metrics within rounding).
> 2. The substation `0.2.0-candidate` works consistently across the
>    full HF AndrzejDD upload.
>
> But this result does NOT TEST:
> - Cross-team generalization (different uploader, different
>   institution).
> - Cross-source generalization (different drone fleet, different
>   substation site, different sensor).
> - Cross-distribution geographic generalization.
>
> **A stronger substation held-out** was attempted 2026-05-26 via
> Roboflow `university-bswxt/substation-eobt2` (per ADR-0007
> §Alternative A) but **REJECTED** because the host page has no
> license field visible — fails ADR-0008 §Criterion 3 (license
> explicit on publication-host page). The ADR-0007 §Alternative A
> "Public Domain" claim was an unverified ADR-drafting-time
> assertion; verification on 2026-05-26 corrected the record. See
> the 61st audit-doc follow-up. **No remaining public-corpus
> stronger-held-out option for substation is currently identified.**
> `-shadow` advancement now gated EXCLUSIVELY on per-tenant
> Candidate 6 utility O&M imagery per ADR-0004 §155.
>
> **Same-strength** as solar's cross-sample IRSAD held-out (59th
> follow-up); **WEAKER** than agriculture's cross-team GWHD held-out
> (58th follow-up; 29 non-overlapping institutions across 4 continents)
> or methane's cross-instrument EMIT V002 held-out (57th follow-up;
> satellite vs airborne; different retrieval algorithm).
>
> **Stage stays at `-candidate`.** Cross-split same-upload held-out
> does NOT satisfy the cv-ml hard rule's "different SITE than training"
> in any meaningful sense. `-shadow` advancement remains gated on
> Roboflow university-bswxt adoption OR per-tenant Candidate 6 utility
> imagery per ADR-0004 §155.
>
> Full per-class metrics + confusion matrix: `ml/training/substation/checkpoints/component/eval_huggingface_andrzejdd_test.json`.

---


> ## Real-data training run (2026-05-25, PROMOTED to `0.2.0-candidate`)
>
> Per ADR-0007, the platform adopted HuggingFace
> `AndrzejDD/15-class-Substation-Equipment` (Apache-2.0) as the Stage 1
> first-real-data corpus for `component_classifier`. The adoption
> workstream completed 2026-05-25; this head is now at
> `0.2.0-candidate` (real-data-trained, still `-candidate` per the
> cv-ml held-out-customer-SITE rule).
>
> ### Training-run summary
>
> - **Corpus**: 5,023 train + 601 val images → 144,709 train + 17,334
>   val tiles after YOLO-bbox cropping + RGB→single-channel luminance
>   conversion (`scripts/adapt_huggingface_andrzejdd_to_npz.py`).
> - **Trainer**: `scripts/train_substation_component_huggingface_andrzejdd.py`
>   wrapping the existing `train()` entrypoint at
>   `ml/training/substation/component_classifier_train.py`. AdamW
>   lr=1e-3, weight_decay=1e-4, cosine LR, batch_size=32, 10 epochs,
>   inverse-frequency class weights (zero for uncovered classes).
> - **Wall-clock**: 38.2 min on CPU (much faster than the ResNet-based
>   GWHD agriculture runs because `ComponentClassifier` is a small
>   3-block CNN — Conv2d 5×5 stride 2 → 3 residual blocks → global
>   pool → 10-class linear head).
> - **Best epoch**: 9 (last epoch — clean convergence, no overfitting
>   in the balanced-accuracy signal even though val_loss plateaued).
> - **Promotion criterion**: balanced accuracy over 6 covered platform
>   classes ≥ 0.30 AND reachable_classes ≥ 6. Both passed (balanced_acc
>   = 0.9597 ≫ 0.30; reachable_classes = 7).
>
> ### Real-data metrics (HuggingFace AndrzejDD val split, 17,334 tiles)
>
> | Metric | Value |
> |---|---|
> | val_top1 (raw, all 10 classes) | **0.9768** |
> | val balanced accuracy (6 covered classes, mean per-class recall) | **0.9597** |
> | reachable classes (non-zero predictions) | 7 / 10 |
>
> Per-platform-class recall + precision (val split, ordered by support):
>
> | Class | Recall | Precision | Val support |
> |---|---|---|---|
> | insulator | 0.9876 | 0.9870 | 10,316 |
> | disconnect_switch | 0.9759 | 0.9582 | 3,359 |
> | unknown | 0.9532 | 0.9693 | 1,324 |
> | ct_pt | 0.9345 | 0.9610 | 1,054 |
> | arrester | 0.9449 | 0.9710 | 708 |
> | breaker | 0.9596 | 0.9700 | 371 |
> | transformer_tank | 0.9554 | 0.9279 | 202 |
> | **bushing** | n/a (zero training samples) | n/a | **0** |
> | **transformer_radiator** | n/a (zero training samples) | n/a | **0** |
> | **conductor** | n/a (zero training samples) | n/a | **0** |
>
> ### Honest scope caveats (carry-over from ADR-0007 + confirmed by training-run results)
>
> 1. **Three platform classes have ZERO training data**: `bushing`,
>    `transformer_radiator`, `conductor`. The head will predict these
>    classes essentially never (the val split also has zero samples in
>    these classes, but production deployment captures of these
>    components will be misclassified into the 6 covered classes or
>    `unknown`). Operator review at deployment must spot-check these
>    classes against ground-truth photos before relying on the head's
>    output for them.
> 2. **Disconnect_switch class is heavily aggregated**. Six of fifteen
>    source classes (Open/Closed blade × 2 + Open/Closed tandem × 2 +
>    Fuse + Tripolar) map to `disconnect_switch`. The head can identify
>    "this is a disconnect" but cannot discriminate the source sub-
>    variants. If a future deployment needs to distinguish e.g.
>    open-blade vs closed-blade disconnects, this requires either a
>    re-trained head with a finer-grained taxonomy or a follow-on
>    classifier on top.
> 3. **Mixed distribution + substation source scope**. The HuggingFace
>    corpus includes pole-mounted distribution equipment (Fuse
>    disconnect, Recloser, Muffle) alongside substation-yard equipment.
>    The val metrics above are computed on the same-distribution split,
>    NOT on pure-substation-yard imagery. Deployed accuracy on pure
>    substation-yard captures (transformer banks, switchgear bays,
>    breaker frames) may be lower because the head has learned features
>    that include the visual signature of pole-mounted equipment.
> 4. **Channel-count reduction (RGB → luminance)**. Adapter converts
>    source RGB to single-channel ITU-R BT.601 luma to preserve the
>    existing `in_channels=1` head architecture. Chromatic information
>    is dropped. A future `in_channels=3` architecture revision could
>    improve discrimination of chromatically-distinct equipment (e.g.
>    painted-vs-galvanized steel transformer tanks). Tagged as out-of-
>    scope future work in ADR-0007.
> 5. **Stays at `-candidate`, NOT `-shadow`**. The val split is from
>    the same image pool as train; this is NOT held-out-customer-site
>    validation per the cv-ml hard rule. `-shadow` advancement remains
>    gated on per-tenant Candidate 3 utility O&M data (per ADR-0004 §155)
>    OR a published held-out-site benchmark (e.g. IEEE PES Substation
>    Subcommittee corpus per ADR-0004 §155 third-ranked path).
> 6. **Confusion-pattern signal**. The val confusion matrix shows
>    visually-sensible cross-class confusion: insulator ↔
>    disconnect_switch (porcelain insulators sit on disconnect-switch
>    frames in the source images); ct_pt ↔ insulator (both have
>    stacked-disc structures); arrester ↔ insulator (lightning arresters
>    are vertical insulator stacks). These confusion patterns suggest
>    the head has learned MEANINGFUL features and is not just memorising
>    the dominant class.
>
> ### Apache-2.0 attribution (per ADR-0007)
>
> > Trained / derived from the "15-class-Substation-Equipment" dataset
> > by AndrzejDD on HuggingFace, available at
> > `https://huggingface.co/datasets/AndrzejDD/15-class-Substation-Equipment`.
> > Used under the Apache License 2.0; the NOTICE file from the upstream
> > distribution is preserved in `_external/huggingface_andrzejdd/NOTICE`
> > (if present in the source distribution; the upstream README.md does
> > not currently include a NOTICE file as of 2026-05-25, so this adapter
> > preserves only the LICENSE-as-known and the upstream URL).
>
> The attribution string is hard-coded as `ATTRIBUTION_VERBATIM` in
> `scripts/adapt_huggingface_andrzejdd_to_npz.py` so any downstream
> artefact derived from this checkpoint auto-carries the attribution
> verbatim. The MANIFEST.json at
> `ml/training/substation/data/component_huggingface_andrzejdd_v1/MANIFEST.json`
> and the training-run JSON at
> `ml/training/substation/checkpoints/component/training_run_huggingface_andrzejdd.json`
> both carry the same attribution string.
>
> ### Diagnostic checkpoints preserved
>
> The synthetic-trained `0.1.0-candidate` remains on disk at
> `ml/training/substation/checkpoints/component/component_classifier-0.1.0-candidate.pt`
> for diagnostic comparison; it is superseded for operational purposes
> by `0.2.0-candidate.pt`. Per-epoch diagnostic checkpoints
> (`epoch_*.pt`) are NOT committed to git (per the `.gitignore`
> exclusion landed with the initial commit).

---

> ## Stage 1 first-real-data adoption — ADR-0007 (2026-05-25, Proposed)
>
> Per ADR-0004's substation-domain real-data adoption framework, the
> Stage 1 selection for `component_classifier` landed 2026-05-25 under
> ADR-0007: `docs/adr/ADR-0007-substation-component-classifier-first-real-data-adoption.md`.
>
> ### Selected corpus
>
> **HuggingFace `AndrzejDD/15-class-Substation-Equipment`** —
> Apache-2.0 licensed (explicit on dataset card 2026-05-25), ~8.42 GB,
> 15 source equipment classes mapped onto the platform's 10-class
> `ComponentClassifier.CLASS_NAMES` taxonomy via a per-source-class
> mapping table. RGB substation-yard imagery; the adapter converts to
> single-channel luminance to compose with the existing `in_channels=1`
> head architecture.
>
> ### Why HuggingFace AndrzejDD specifically
>
> ADR-0004's six incumbent candidates (EPRI public Distribution Imagery;
> SciDB / T-IR11 / arXiv 2311.11214 academic thermal IR; NIST/IEEE PES
> benchmarks; FLIR ADAS) ALL failed the §3 license-explicit-on-host-page
> criterion when re-verified 2026-05-25. HuggingFace AndrzejDD is the
> cleanest publicly-licensed substation-equipment corpus identified;
> Roboflow `university-bswxt/substation-eobt2` (Public Domain, 4-class)
> is the documented alternative if HuggingFace hits an operator-IT-lead-
> review blocker.
>
> ### Honest scope caveats (per ADR-0007)
>
> - **Partial taxonomy.** HuggingFace's 15 source classes don't map 1:1
>   onto the platform's 10-class taxonomy. `class_id=9 (unknown)`
>   absorbs the unmapped source classes; some platform classes (likely
>   `ct_pt`, `transformer_radiator`, `conductor`) may be under-
>   represented in the resulting training distribution. The trained
>   head will be best-effort on under-represented classes.
> - **Channel-count reduction.** RGB → single-channel luminance keeps
>   the existing head architecture intact but drops chromatic
>   information. Future architecture revision to `in_channels=3` is
>   flagged in ADR-0007's "Out of scope" section.
> - **Stays at `-candidate`, NOT `-shadow`.** Same posture as
>   `plant_counter-0.2.0-candidate` per ADR-0006. `-shadow` advancement
>   requires held-out-customer-site validation per the cv-ml hard rule.
> - **Three sibling heads remain at scaffold.** ADR-0007 advances
>   `component_classifier` ONLY. `thermal_anomaly_detector` is gated on
>   Candidate 3 (per-tenant utility O&M imagery) per ADR-0004 §155;
>   `corona_detector` is gated on UV-modality data;
>   `vegetation_encroachment` is gated on `geo/` photogrammetry
>   independent of dataset adoption.
>
> ### Apache-2.0 attribution (mandatory at follow-up workstream)
>
> Once the adapter + trainer run lands the `0.2.0-candidate` checkpoint,
> the following Apache-2.0 attribution string MUST appear in:
> `ml/training/substation/data/component_huggingface_andrzejdd_v1/MANIFEST.json`,
> the training-run summary JSON, the model card "Training data" section
> (where it currently says "synthetic v1"), and any customer-facing
> deliverable that incorporates output from the trained head:
>
> > Trained / derived from the "15-class-Substation-Equipment" dataset
> > by AndrzejDD on HuggingFace, available at
> > `https://huggingface.co/datasets/AndrzejDD/15-class-Substation-Equipment`.
> > Used under the Apache License 2.0; the NOTICE file from the upstream
> > distribution is preserved in this platform's
> > `_external/huggingface_substation_andrzejdd/NOTICE` at adoption.

---

> ## ⚠ Training-data caveat — SUPERSEDED 2026-05-25 by ADR-0007 AndrzejDD real-data adoption
>
> **This section describes the historical 0.1.0-candidate synthetic-only
> state.** The current head is `component_classifier-0.2.0-candidate`,
> trained on real HuggingFace AndrzejDD data per ADR-0007 (see top-of-card
> "Real-data training run" + the 33rd/47th/57th-follow-up adoption-pattern
> precedent). Retained below as historical record per the 67th-follow-up
> MS1 fix. Original caveat text preserved verbatim for audit traceability:
>
> **The 0.1.0 `-candidate` checkpoint was trained on synthetic data only.**
> The training crops were procedurally generated by
> `scripts/generate_substation_component_synthetic_dataset.py` — 100 train +
> 20 val crops per class (1000 + 200 total) at 64×64 px, single-channel
> thermal pseudo-imagery with stylised geometric shapes per class.
> **No real substation imagery has been seen by this model.**
>
> Top-1 accuracy = macro-F1 = 1.000 on the synthetic val split.
> **These numbers reflect that the architecture can fit stylised
> procedural shapes, not that it can classify real substation
> equipment.** Real captures have:
>
> - **NERC CIP / BCSI overlay** that must be applied before any
>   real-data training can begin (compliance agent owns this gate).
> - **Sensor NUC drift, perspective distortion, occlusion** from open
>   disconnect blades, conductor bundles, structural members.
> - **Photographic ambiguity** between CT and PT housings, polymer vs
>   porcelain insulators, painted vs galvanized steel surfaces — all of
>   which the synthetic generator does not reproduce.
> - **Real component diversity** (hundreds of OEM-specific morphologies)
>   that the 10-class procedural taxonomy cannot stand in for.
>
> The downstream publishability gate in `tnv/substation.py` continues to
> refuse any non-`-prod` record for customer delivery. `-candidate` is
> the appropriate stage for "trained but not real-data-validated".

## Intended use

Multiclass classification and coarse segmentation of primary
electrical-substation hardware components in single-frame inspection
imagery. Consumes either:

- A calibrated `(H, W)` float32 °C array from
  `thermography.extract.substation.extract_thermal_frame`, or
- A `(H, W, 3)` uint8 sRGB image from
  `thermography.extract.substation.extract_rgb_frame`.

Emits `SubstationDetection` polygons in WGS84 with `head_key="component"`,
`component_class` drawn from the 10-way closed set
(`bushing`, `ct_pt`, `breaker`, `disconnect_switch`,
`transformer_radiator`, `transformer_tank`, `insulator`, `conductor`,
`arrester`, `unknown`), and a conservative default `component_material`
that the `thermal_anomaly_detector` reads to drive the two-pass ε
correction.

Primary use cases:

- Producing per-component polygons for the thermal-anomaly head's
  NETA Table 100.18 ΔT-vs-phase-reference logic.
- Tagging the WHERE of a vegetation-encroachment detection on a visual
  RGB pass.
- Feeding the review UI's per-component badge / phase overlay.

## Out-of-scope use

- NETA Table 100.18 severity classification — that is `thermal_anomaly_detector`'s
  job, gated by load (`NETA_LOAD_REFERENCE_PERCENT`) and ε reliability
  (`UNRELIABLE_MATERIALS`).
- Corona / partial-discharge detection — `corona_detector`'s job;
  inputs are a UV photon-count map, not RGB or thermal.
- Vegetation encroachment severity — `vegetation_encroachment`'s job;
  this head does NOT compute clearance distance.
- Defect-level reporting (oil leaks, rust, broken insulators, bushing
  cracks). Those are future per-class secondary heads.
- Inspections under conditions that violate ISO 18434-1 §6.2 (sustained
  wind > 5 m/s) — the upstream extraction blocks those at the
  orchestrator level via `wind_too_high` blocking flag.
- **Any quantitative regulatory or customer-facing reporting at the
  current `-candidate` stage.** Real-data training + held-out-site
  evaluation are prerequisites for `-shadow`.

## Training data

### 0.1.0 (current) — `synthetic_v1`

**Source**: `scripts/generate_substation_component_synthetic_dataset.py` (in-repo).

| Property | Value |
|---|---|
| Generator                | `scripts/generate_substation_component_synthetic_dataset.py` |
| Seed                     | 42 |
| Crop size                | 64×64, single channel float32 (thermal pseudo-°C) |
| Per-class train crops    | 100 (1000 total across 10 classes) |
| Per-class val crops      | 20 (200 total across 10 classes) |
| Class set                | `bushing`, `ct_pt`, `breaker`, `disconnect_switch`, `transformer_radiator`, `transformer_tank`, `insulator`, `conductor`, `arrester`, `unknown` |
| Class balance            | Perfectly uniform — 10% per class in both train and val |
| Procedural shapes        | Stylised geometric primitives (vertical cylinder + sheds for bushing; barcode of fins for transformer_radiator; "H" pattern for disconnect_switch; etc. — see generator source for the per-class factory) |
| Ambient / body temps     | Ambient ~18°C + N(0,0.3); component bodies in [24°C, 32°C] + N(0,0.6); weather sheds 1.5°C cooler than body |
| Provenance manifest      | `ml/training/substation/data/synthetic_v1/MANIFEST.json` |

**Pending — production data plan** (any of these enables a path to `-shadow`):

- **EPRI Substation Component Imagery (ESCI-like)** — utility-shared
  labelled crops covering the IEC 62271 / NETA component taxonomy.
  Subject to utility-by-utility data-sharing agreement; the `compliance`
  agent owns the legal review. NERC CIP classification of the labels
  themselves needs to be confirmed before any commit.
- **Customer field captures with operator-drawn polygons** — large but
  noisy; would require label-noise-aware training and a careful
  BCSI/CEII scrub before any data leaves the utility's perimeter.
- **Real synthetic with CAD-rendered substation imagery** — more
  rigorous than the current procedural geometric shapes (a yard rendered
  with real OEM CAD models, lighting, sensor noise). Useful as a
  pretrain stage before customer-site fine-tune.

License and provenance must be documented for every source before any
training run is committed (cv-ml hard rule; reinforced by NERC CIP).

## Eval data

**Current**: `synthetic_v1/val` split (200 crops, 20 per class). Same
distribution as train; held out at generation time.

**Long-term benchmark target**: **IEEE PES Substation Inspection
benchmarks** or a documented utility-shared corpus. The harness at
`ml/eval/substation/evaluate.py` is the only sanctioned way to populate
real-data rows in the metrics table; do not paste numbers from anywhere
else.

## Metrics

**Current canonical (0.2.0-candidate, AndrzejDD real-data)**: see top-of-
card "Real-data training run (2026-05-25)" section for the AndrzejDD
post-training metrics. Headline: val_top1=0.9768; balanced_acc over 6
covered classes=0.9597. 3 of 10 platform classes (bushing,
transformer_radiator, conductor) have ZERO source coverage and are
at-or-near-random per the honest-scope caveats below.

**Historical (0.1.0-candidate, synthetic v1)** — SUPERSEDED, retained
for diagnostic comparison per the 67th-follow-up MS1 fix:

> Every row below is from the `synthetic_v1/val` split (200 crops, 20
> per class). The numbers demonstrate that the training pipeline
> composes and the architecture can fit the procedural distribution —
> they do **not** demonstrate production readiness on real substation
> imagery.

| Metric (0.1.0 synthetic v1) | Value (synthetic v1 val, epoch 9 = best val_loss) |
|---|---|
| Top-1 accuracy             | **1.000** (200 / 200) |
| Macro F1                   | **1.000** |
| Per-class precision/recall/F1 | All 10 classes at **1.000 / 1.000 / 1.000** |
| Cross-entropy val loss     | 0.0041 |
| Best epoch                 | 9 of 10 |

Confusion matrix on the synthetic val split — perfectly diagonal:

```
GT \ pred  bush  ct_p  brea  disc  tran-rad  tran-tnk  insu  cond  arre  unkn
bushing      20     0     0     0       0         0      0     0     0     0
ct_pt         0    20     0     0       0         0      0     0     0     0
breaker       0     0    20     0       0         0      0     0     0     0
disconnect    0     0     0    20       0         0      0     0     0     0
trans-rad     0     0     0     0      20         0      0     0     0     0
trans-tank    0     0     0     0       0        20      0     0     0     0
insulator     0     0     0     0       0         0     20     0     0     0
conductor     0     0     0     0       0         0      0    20     0     0
arrester      0     0     0     0       0         0      0     0    20     0
unknown       0     0     0     0       0         0      0     0     0    20
```

Loss curve (train_loss / val_loss / top-1 / macro-F1):

| Epoch | train_loss | val_loss | Top-1 | Macro F1 | LR |
|---|---|---|---|---|---|
| 0 | 0.6518 | 0.3081 | 0.875 | 0.854 | 9.76e-04 |
| 1 | 0.1518 | 0.1326 | 0.945 | 0.938 | 9.05e-04 |
| 2 | 0.0821 | 0.0612 | 0.985 | 0.985 | 7.94e-04 |
| 3 | 0.0161 | 0.0123 | 0.995 | 0.995 | 6.55e-04 |
| 4 | 0.0068 | 0.0131 | 0.995 | 0.995 | 5.00e-04 |
| 5 | 0.0043 | 0.0063 | 0.995 | 0.995 | 3.45e-04 |
| 6 | 0.0039 | 0.0058 | 0.995 | 0.995 | 2.06e-04 |
| 7 | 0.0026 | 0.0062 | 0.995 | 0.995 | 9.55e-05 |
| 8 | 0.0029 | 0.0046 | 1.000 | 1.000 | 2.45e-05 |
| 9 | 0.0028 | **0.0041** ⭐ | **1.000** | **1.000** | 0.00e+00 |

Notable convergence trajectory: at epoch 0 the model confused
**insulator with bushing** badly (insulator recall = 0.10 — the model
called 18 of 20 insulator crops as bushings; their procedural shapes
share the "vertical body + horizontal banding" signature). By epoch 3
this was resolved (insulator recall ≥ 0.95). Real substation imagery
would not converge this cleanly — see the "Known failure modes" section
for why.

Smoke check on the loaded `-candidate` checkpoint (procedural crops
generated with a different seed than the training set):

| GT class | Predicted class | Predicted probability |
|---|---|---|
| bushing | bushing | 0.997 |
| transformer_radiator | transformer_radiator | 1.000 |
| unknown | unknown | 1.000 |

### Training environment

| Property | Value |
|---|---|
| Architecture                 | `ComponentClassifier(in_channels=1, base_channels=32, num_classes=10)` — small ResNet (stem + 3 residual blocks at strides 2, 2, 2) |
| Loss                         | Cross-entropy |
| Optimiser                    | AdamW (lr=1e-3, weight_decay=1e-4) |
| LR schedule                  | CosineAnnealingLR over 10 epochs |
| Batch size                   | 16 |
| Epochs                       | 10 |
| Device                       | CPU |
| Mixed precision              | Off (CPU-only run) |
| Wall-clock duration          | ~19 seconds (10 epochs × ~1.9 / epoch on 1000 crops) |
| Reproducibility seeds        | torch=42, numpy=42, dataset=42 |
| Run summary                  | `ml/training/substation/checkpoints/component/training_run.json` |
| Checkpoint                   | `ml/training/substation/checkpoints/component/component_classifier-0.1.0-candidate.pt` |

## Known failure modes

- **Synthetic-to-real distribution shift is severe.** The training data
  is stylised geometric shapes on uniform thermal backgrounds. Real
  drone-altitude substation captures have:
  - Multi-component clutter in a single crop (several components at
    different distances).
  - Background structure (control buildings, cabling, fences,
    vegetation) the synthetic generator does not produce.
  - Off-axis perspective and varying scale that the always-centred
    synthetic shapes do not exercise.
  - Sensor noise floors, NUC drift, dropped pixels that the synthetic
    Gaussian noise does not capture.
  This checkpoint should NOT be expected to generalise to real captures
  without retraining on real labelled data.
- **Class-disambiguation training is shallow.** The synthetic
  procedural shapes are designed to be DISTINGUISHABLE; in real
  captures, CT vs PT housings, polymer vs porcelain insulators, and
  painted vs galvanized steel surfaces are notoriously hard. The
  perfect val confusion matrix in this checkpoint does not mean the
  model has learned the actual photographic discriminators — only that
  it has learned the synthetic ones.
- **Occlusion behind disconnect blades.** Open-state disconnect-switch
  blades obscure the components immediately behind them; the classifier
  tends to call the visible-foreground assembly rather than the actual
  component of interest. The review UI should overlay the substation
  single-line diagram so operators can confirm.
- **CT vs PT housing lookalike.** Current transformers and potential
  transformers share porcelain-housed cylindrical morphology; from
  drone-altitude angles the discriminator is the secondary-winding
  conduit / mid-section profile, which the scaffold cannot resolve.
  Expect frequent CT/PT confusion until a candidate-stage classifier
  with cross-modality features lands.
- **Polymer-vs-porcelain ambiguity from angle.** Off-axis captures of
  polymer-housed equipment can read as porcelain due to UV-degraded
  surface texture and glossy weather-shed coatings. Material
  misclassification feeds directly into the thermal head's two-pass ε
  correction; the `UNRELIABLE_MATERIALS` gate provides a partial
  backstop only.
- **Crop size is small (64×64).** The current training expects modest
  crops. A real-data deployment will need either retraining at a larger
  crop size (likely 224×224 or 256×256 to handle the spatial detail of
  real substation imagery) or operating on tiled patches of a larger
  ortho.

## Regulatory note

- **ANSI/NETA MTS-2019 §9** and the component taxonomy in **IEC 62271
  series** (high-voltage switchgear) are the standards basis for the
  closed set of component classes. The taxonomy is owned by `compliance`
  agent; deviations from the upstream IEC list (e.g. splitting
  `transformer_tank` vs `transformer_radiator` for thermal-handling
  reasons) are noted in the closed-set definition in
  `ml/inference/substation/record.py`.
- **IEEE Std 1584-2018 (arc flash)** is consumed only indirectly — the
  consequence of misclassifying an arrester as an insulator is that the
  thermal head applies the wrong default ε and may miss an incipient
  arrester defect; arc-flash IFC stays at the operator's IFC procedure
  level, not at this model.
- **NERC CIP-011-3** (Cyber Security — Information Protection) — every
  emitted `SubstationDetection` carries `nerc_cip_classification`
  propagated unchanged from the upstream extraction (this model never
  produces a BCSI/CEII classification). Retention follows the platform-
  wide data-classification policy: BCSI records are encrypted at rest,
  access-logged, and retained per the utility's CIP-011 / CIP-008
  retention schedule (3-year minimum on the platform side).
- **18 CFR § 388.113** (FERC CEII rule) — component-level images that
  identify the bay and reveal physical condition can satisfy the CEII
  test even before any thermal severity is computed; the classifier
  output is therefore inherited as the same classification as the
  upstream extraction.
- **Synthetic-data candidate MUST NOT back any regulator-facing or
  customer-facing artefact.** `tnv/substation.py` enforces this via the
  publishability gate (`-prod` only); the model card reinforces it.

## Stage promotion criteria

Stages: `scaffold` → `candidate` → `shadow` → `prod`.

| To | Criteria | Status |
|---|---|---|
| `candidate` | Training pipeline composes end-to-end. Loadable via `from_pretrained()`. Synthetic-data validation acceptable (0.1.0); real-data training landed for 0.2.0 per ADR-0007 AndrzejDD adoption. | ✓ **Current state: `0.2.0-candidate` (HuggingFace AndrzejDD real-data).** |
| `shadow` | Real-data training on a documented utility-shared or EPRI-equivalent corpus, with NERC CIP data-classification scrub and a signed data-sharing agreement. Held-out-site evaluation passing thresholds committed to `ml/eval/substation/<date>/`. ADR under `docs/adr/` documenting the dataset choice + license + BCSI/CEII handling. | Pending — utility data-sharing agreement is the gating item. |
| `prod` | Shadow-mode evidence over a documented utility survey campaign with no critical regressions; compliance sign-off on the IEC 62271 / NETA taxonomy mapping for the customer; cross-check with the `thermography` agent on the two-pass ε flow when the material classifier is real (not the conservative `_DEFAULT_MATERIAL_BY_CLASS` stub). | Blocked on `-shadow`. |

**Note on the synthetic→real progression**: the 0.1.0 `-candidate` was
promoted from `-scaffold` on synthetic-only validation (documented
transparently as a stepping stone). The 0.2.0 `-candidate` (current)
landed the real-data step under ADR-0007 with AndrzejDD HuggingFace
corpus, satisfying the strict reading of `-candidate` = real-data-
validated. The path to `-shadow` still requires a held-out-customer-site
evaluation or NERC CIP-cleared utility benchmark — same gating as
before; the 0.2.0 advance is on the real-data axis, not the held-out
axis.

## Maintainer / contact

TODO — assign before `-shadow` promotion.
