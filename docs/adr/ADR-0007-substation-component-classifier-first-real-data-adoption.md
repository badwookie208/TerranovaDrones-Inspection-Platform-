# ADR-0007: Substation `component_classifier` first-real-data adoption — HuggingFace AndrzejDD Apache-2.0

- **Status**: Proposed
- **Date**: 2026-05-25
- **Domain**: Electrical substation — `ml/inference/substation/models/component_classifier.py` + `ml/training/substation/component_classifier_train.py` + `ml/cards/substation/component_classifier.md`
- **Decision-makers**: Platform owner; cv-ml agent (training pipeline); compliance agent (License + Authorisation Trail row); operator IT lead (per-deployment supplier-relationships §4.1 onboarding).

## Honest scope statement — read first

This ADR lands **Stage 1 first-real-data adoption** for the substation `component_classifier` head **ONLY**. The three sibling heads — `thermal_anomaly_detector`, `corona_detector`, `vegetation_encroachment` — remain at synthetic-only `-scaffold` per ADR-0004's first-adoption analysis (Candidate 3 per-tenant utility O&M imagery is the gating path for `thermal_anomaly_detector`; UV modality has no public corpus for `corona_detector`; `vegetation_encroachment` is blocked on the `geo/` photogrammetry stub independent of dataset adoption).

This ADR is **the substation analogue of ADR-0006 (GWHD adoption for agriculture)** — same shape: one publicly-licensed corpus advances one head from synthetic `-candidate` to real-data `-candidate`, with explicit honest-scope caveats about partial taxonomy coverage and held-out-site validation gating any future `-shadow` advancement.

The selection IS made here (unlike ADR-0004 which was a framework). The adapter + training run is a follow-up workstream that lands `component_classifier-0.2.0-candidate.pt`.

## Context

### Current state

`component_classifier-0.1.0-candidate` was promoted 2026-05-22 against the platform-synthetic v1 generator (per ADR-0002 sibling format decision for the substation domain — same `.npz` per-tile contract). The model card honestly documents the synthetic-only ceiling: per-class equipment shapes are platform-owner-generated and lack the real-world variance (lens flare, oxidation, paint condition, mounting hardware, weather staining, voltage-class-specific bushing geometry) that production deployments encounter.

The cv-ml hard rule is unambiguous: **"Never deploy a model without a held-out test set from a *different* site than training data."** Synthetic data cannot satisfy this rule by construction.

### Why a Stage 1 selection is possible now

ADR-0004 (substation real-data adoption framework, 2026-05-23) deferred the Stage 1 selection pending operator IT lead onboarding + platform owner cost approval + per-tenant counsel review + compliance sign-off. The 2026-05-25 re-verification surfaced two findings that change the deferral posture for `component_classifier` specifically:

1. **ADR-0004 incumbent candidates 1/2/4/5 all FAIL the §3 license-explicit-on-host-page criterion when re-verified 2026-05-25.**
   - EPRI Distribution Inspection Imagery: "Open Access" label without explicit CC-BY SPDX identifier on the artifact landing page.
   - SciDB Infrared Thermal Image Dataset of HV Electrical Power Equipment: WebFetch returned only page title (no license string retrievable).
   - T-IR11 (MDPI 10.3390/app15010328): HTTP 403; no license redistribution channel visible.
   - arXiv 2311.11214: no data-availability or license statement on abstract page.
   - FLIR ADAS Thermal Dataset: annotations are CC BY-NC-SA 4.0 (NonCommercial) — incompatible with commercial-platform posture; images remain under FLIR proprietary ToU.
2. **Two candidates NOT in the ADR-0004 roster surface with verified explicit permissive licenses on their host pages**:
   - **HuggingFace `AndrzejDD/15-class-Substation-Equipment`** — license string `apache-2.0` (Apache License 2.0) explicit on the dataset card; substation scope; 15 equipment classes; RGB; ~8.42 GB total.
   - **Roboflow Universe `university-bswxt/substation-eobt2`** — license string "Public Domain" explicit on the project page; substation scope; 4 equipment classes; RGB; ~2,000 images.

These two candidates meet ADR-0004 §3 license-explicit-on-host-page Criterion **today** (2026-05-25), which the incumbent thermal-IR substation candidates do not. The substation Stage 1 adoption surface therefore narrows to a RGB `component_classifier` advancement; thermal-IR head advancement remains deferred to Candidate 3.

### Why `component_classifier` specifically (and not the other three heads)

Per the cv-ml readiness assessment (2026-05-25):

| Head | Current stage | Public-data Stage 1 path | Blocker |
|---|---|---|---|
| `component_classifier` | `0.1.0-candidate` (synthetic) | **AVAILABLE** — HuggingFace AndrzejDD (RGB substation equipment) | None |
| `thermal_anomaly_detector` | `0.1.0-scaffold` | **NOT AVAILABLE** — no public corpus delivers per-pair operator-confirmed ΔT scalars + NETA tier labels | Candidate 3 per-tenant DPA addendum + CIP-004-7 |
| `corona_detector` | `0.1.0-scaffold` | **NOT AVAILABLE** — UV (240-280 nm solar-blind) modality is not in any publicly-distributed dataset roster | Per-utility calibration + utility-tenant data |
| `vegetation_encroachment` | `0.1.0-scaffold` | **NOT APPLICABLE** — head's bbox-area-tier severity heuristic is an acknowledged stub pending `geo/` photogrammetry; even an ideal vegetation-mask corpus does not unblock advancement | `geo/` photogrammetry workstream (independent of dataset adoption) |

This pattern is **fully analogous to GWHD/ADR-0006** for the agriculture domain: that adoption advanced `plant_count` past the synthetic ceiling while `crop_stress`, `plant_count_points`, and `weed` stayed at `-scaffold`. The substation analogue here is the same: one head moves, three stay.

---

## Decision

**The platform adopts HuggingFace `AndrzejDD/15-class-Substation-Equipment` (Apache-2.0) as the Stage 1 first-real-data corpus for the substation `component_classifier` head.**

- **Selected corpus**: `huggingface.co/datasets/AndrzejDD/15-class-Substation-Equipment`
- **License**: Apache License 2.0 (SPDX `Apache-2.0`) — explicit on the dataset card.
- **Modality**: RGB substation equipment imagery.
- **Estimated scale**: ~8.42 GB total, ≥100 samples per class across 15 equipment classes (per the dataset card's train / validation / test split structure).
- **Roboflow `university-bswxt/substation-eobt2` (Public Domain, 4-class RGB)** is documented as the **alternative** Stage 1 corpus in case the HuggingFace adoption hits an unexpected blocker (e.g., anonymisation posture is non-conformant on operator IT lead review). The smaller class taxonomy (4 vs 15) makes it the lower-coverage option; selection-by-elimination if Apache-2.0 falls through.

**Promotion outcome**: `MODEL_VERSION_REGISTRY["component"]` bumps from `0.1.0-candidate` (synthetic) to `0.2.0-candidate` (real-data-trained). **Stays at `-candidate`**, NOT `-shadow`, per the cv-ml hard rule on held-out-customer-SITE validation — the same posture as `plant_counter-0.2.0-candidate` per ADR-0006.

### Why Apache-2.0 + HuggingFace primary over Public Domain + Roboflow alternative

- **License operational hygiene**: Apache-2.0 carries an explicit attribution + state-changes clause that maps cleanly to the platform's `intellectual_property.md` §3 license inventory (joining the existing `streamlit`, `opencv-python`, `pip-audit` Apache-2.0 rows). Public Domain is operationally cleaner (no attribution) but is harder to defend in supplier-relationships §4.1 due-diligence reviews because it has no SPDX identifier and no upstream-version traceability — an operator IT lead onboarding the corpus through the supplier register prefers a documented OSS license to a "Public Domain" string.
- **Taxonomy coverage**: 15 classes vs 4 classes. The platform's `ComponentClassifier.CLASS_NAMES` is a 10-class taxonomy (`bushing`, `ct_pt`, `breaker`, `disconnect_switch`, `transformer_radiator`, `transformer_tank`, `insulator`, `conductor`, `arrester`, `unknown`). HuggingFace's 15 source classes give the adapter more candidates to map onto the 10-class destination; Roboflow's 4 classes leave 6 of 10 platform classes unrepresented.
- **Dataset structure**: HuggingFace ships with a structured train/val/test split via the standard `datasets` library load pattern; Roboflow Universe distributions typically ship as flat YOLO/COCO archives that the adapter must split itself (more adapter complexity).

### Integration plan

The adapter + training workstream follows the GWHD/ADR-0006 pattern:

1. **Operator IT lead** onboards HuggingFace as a Category 11-adjacent **Training-data source** supplier per `compliance/frameworks/supplier_relationships.md` §4.1. Apache-2.0 license + HuggingFace's SOC 2 Type 2 (verified at operator-IT-lead-onboarding moment) satisfy the §4.1 step 3 universal High-risk criteria. The supplier register row is created with `category = "Training-data source (academic / community-distributed)"` and `risk_level = "Low"` (permissive license + public distribution + no PII at the dataset level).
2. **Compliance agent** populates the `intellectual_property.md` §4.2 row for the dataset adoption: `License = Apache-2.0`, `Authorisation Trail = dataset card landing-page verification + Apache-2.0 NOTICE preservation`, `Attribution = "AndrzejDD on HuggingFace (15-class-Substation-Equipment)"`.
3. **Operator** downloads the corpus to `_external/huggingface_substation_andrzejdd/` (gitignored per the platform's existing pattern for `_external/`). Anonymisation posture is verified at this step by spot-checking 20 random images for EXIF metadata / GPS / equipment-nameplate readability; if any bay-identifiable metadata is present, the operator either (a) drops the corpus and falls back to the Roboflow alternative, OR (b) runs the existing `tnv/ingest_scrub.py` EXIF-scrub pass before adaptation.
4. **cv-ml agent** authors `scripts/adapt_huggingface_andrzejdd_to_npz.py`:
   - Loads the corpus via `datasets.load_dataset("AndrzejDD/15-class-Substation-Equipment")`.
   - Maps the 15 source classes onto the 10-class `ComponentClassifier.CLASS_NAMES` taxonomy. The mapping table is the adapter's primary contract artefact (one row per source class → platform class, with `class_id=9 (unknown)` for source classes that don't fit any platform class — those samples are still useful as "negative" training signal for the catch-all `unknown` bucket).
   - Emits per-crop `tile_*.npz` files at `ml/training/substation/data/component_huggingface_andrzejdd_v1/{train,val}/` matching the existing `SubstationComponentDataset` loader contract: `image` (float32 H×W) + `class_id` (int8 ∈ {0..9}). Channel-count adapter: source RGB is converted to single-channel via per-tile luminance (`0.2989 R + 0.5870 G + 0.1140 B`) so the existing `in_channels=1` head architecture composes unchanged. **Honest caveat**: this is a deliberate channel reduction; future work may bump the head to `in_channels=3` for full RGB. Documented in the adapter's `MANIFEST.json` per ADR-0002 invariant.
   - Writes `MANIFEST.json` with: per-corpus provenance (source URL, license string verbatim, dataset version / sha, retrieval datetime), per-split tile counts, per-class tile counts, source-class-to-platform-class mapping table, anonymisation-spot-check log.
5. **cv-ml agent** authors `scripts/train_substation_component_huggingface_andrzejdd.py` mirroring `scripts/train_agriculture_plant_counter_gwhd.py`'s shape: AdamW + cosine LR + cross-entropy loss + best-epoch-by-val-accuracy promotion rule.
   - **Promotion rule** (enforced in the trainer per ADR-0006 §promotion-rule precedent): `component_classifier-0.2.0-candidate.pt` is written ONLY if best-epoch val accuracy exceeds the synthetic-corpus-trained `0.1.0-candidate` baseline AND if the 10-class confusion matrix shows non-degenerate spread (no "predict-one-class-everywhere" collapse — the analogue of the plant_counter predict-zero failure mode from the 37th audit-doc follow-up).
6. **Registry bump**: `ml/inference/substation/_version.py` updates `("component_classifier", "0.1.0", "candidate")` → `("component_classifier", "0.2.0", "candidate")`. `ComponentClassifier.from_pretrained()` updates the default checkpoint path.
7. **Audit-doc follow-up** appended to `docs/compliance/regulatory-threshold-audit-2026-05-22.md` documenting the actual training run + verbatim license attribution + honest-scope caveats. Same discipline as the GWHD adoption's 36th follow-up.

---

## Consequences

### Positive

- **Substation `component_classifier` head moves off the synthetic ceiling.** First substation head to reach real-data `-candidate`, matching the agriculture domain's `plant_counter-0.2.0-candidate` posture.
- **Stage 1 selection is HONEST about scope.** The other three substation heads stay at `-scaffold`; the ADR explicitly cross-references ADR-0004's deferral analysis for them. No claim of "substation domain advanced past scaffold" — only one head moves.
- **License posture is operationally clean.** Apache-2.0 is in the platform's existing IP framework license inventory (joining `streamlit`, `opencv-python`, `pip-audit`). No new license class introduced. Roboflow Public Domain alternative documented as backup.
- **Re-verification discipline is reaffirmed.** ADR-0004's incumbent candidates failed Criterion 3 on 2026-05-25 re-verification — this is the exact pattern ADR-0004 §192 warned about ("License verification snapshot ages... Re-verification at adoption is mandatory"). ADR-0007 demonstrates the discipline working.

### Negative

- **Partial-taxonomy adoption** — HuggingFace's 15 source classes don't map 1:1 onto the platform's 10-class taxonomy. Some source classes will collapse to `unknown`; some platform classes (likely `ct_pt`, `transformer_radiator`, `conductor`) may be under-represented in the resulting training distribution. The head's accuracy on under-represented classes will be lower than on well-represented classes. **Honest caveat: trained head is best-effort on the under-represented classes; the model card documents this.**
- **Channel-count reduction** — the adapter converts RGB → single-channel luminance to compose with the existing `in_channels=1` head. This drops chromatic information that might be useful for class disambiguation (e.g., painted-steel transformer tanks vs galvanized-steel structures may be easier to distinguish in RGB than in greyscale). A future head architecture revision to `in_channels=3` is flagged as a follow-up.
- **Stays at `-candidate`, not `-shadow`** — the cv-ml hard rule on held-out-customer-site validation is unsatisfied. No customer-site corpus exists yet to validate against. `-shadow` advancement remains gated on per-tenant Candidate 3 OR a published held-out-site evaluation corpus (e.g., the IEEE PES Substation benchmark per ADR-0004 §155 third-ranked path).
- **Three sibling heads remain at scaffold** — this ADR does not change their posture. `thermal_anomaly_detector` adoption remains gated on Candidate 3; `corona_detector` adoption remains gated on UV-modality data; `vegetation_encroachment` adoption remains gated on `geo/` photogrammetry.

### Out of scope (for this ADR; explicit follow-ups)

- **The actual adapter + training run.** ADR-0007 is the selection. The follow-up workstream authors the adapter script, downloads the corpus, runs the adapter, runs the trainer, writes the audit-doc follow-up, updates the model card.
- **Per-tenant Candidate 3 adoption for `thermal_anomaly_detector`.** Tagged for a future ADR (likely ADR-0008 or later) when a utility tenant onboards with DPA training-data authorisation.
- **`-shadow` advancement of `component_classifier-0.2.0-candidate`.** Requires held-out-customer-site validation; gated on either (a) per-tenant Candidate 3 data for cross-validation, OR (b) the IEEE PES Substation benchmark per ADR-0004 §155.
- **RGB head architecture revision (`in_channels=3`).** Tagged as a future cv-ml workstream; not blocking for the Stage 1 single-channel luminance adoption.
- **Domain-shift evaluation across voltage classes.** The HuggingFace corpus's voltage-class coverage is not documented on the dataset card. The trained head's domain-shift behaviour at unrepresented voltage classes (e.g., 500 kV or 69 kV if not in the source distribution) is honest-scoped via the model card's "Known failure modes" section and the operator's deployment-time review of the per-class confusion matrix.

---

## Alternatives considered

### Alternative A — Adopt Roboflow `university-bswxt/substation-eobt2` (Public Domain, 4-class, 2000 RGB images) instead

Partially adopted as the explicit ALTERNATIVE selection if HuggingFace AndrzejDD hits an unexpected operator-IT-lead-review blocker. Reasoning for not making it the primary: 4 source classes vs 15 means 6 of 10 platform classes are unrepresented even before adapter mapping; Public Domain lacks an SPDX identifier which complicates the supplier-relationships §4.1 register row.

### Alternative B — Defer Stage 1 substation adoption entirely; stay synthetic-only across all four heads

Rejected. The substation `component_classifier` Stage 1 path is genuinely available today (HuggingFace AndrzejDD Apache-2.0 verified on host page); deferring it without cause would violate the platform's progress discipline. The other three heads ARE still deferred — but `component_classifier` does not need to be.

### Alternative C — Wait for an industry-consortium thermal-substation corpus to emerge (e.g., EPRI member subset, IEEE PES benchmark public release)

Considered for `thermal_anomaly_detector` specifically; still the correct posture for that head. Not applicable to `component_classifier` because the public RGB-substation corpus is already available today (HuggingFace AndrzejDD) and waiting on a thermal-specific corpus would also delay the RGB-only head advancement — which is independent.

### Alternative D — Adopt SciDB FLIR C5 or T-IR11 academic thermal substation IR datasets as Stage 1 (per ADR-0004 Candidate 2)

Rejected on 2026-05-25 license re-verification. SciDB landing page returned only title via WebFetch (license string not retrievable); T-IR11 MDPI page returned HTTP 403; arXiv 2311.11214 abstract page has no license statement. ADR-0004 §96 is explicit: "a dataset whose license is not explicit on the publication-host landing page cannot be adopted per the cv-ml hard rule." Honest negative; defer until corresponding-author license confirmation is obtained.

### Alternative E — Adopt EPRI Distribution Inspection Imagery (per ADR-0004 Candidate 1) as Stage 1 cross-tenant `component_classifier` training

Rejected on domain mismatch. EPRI's public Distribution Inspection Imagery is **distribution-infrastructure** (overhead poles + crossarms + insulators on poles), NOT substation-yard equipment (transformer banks, switchgear bays, breaker frames). The platform's `ComponentClassifier` 10-class taxonomy targets substation-yard components; EPRI's distribution taxonomy doesn't compose. Honest negative per ADR-0004 §79.

---

## Verification

- **Dataset URL verified (2026-05-25)**: `https://huggingface.co/datasets/AndrzejDD/15-class-Substation-Equipment`
- **License string verbatim from dataset card (2026-05-25)**: `apache-2.0` (Apache License 2.0).
- **Alternative dataset URL referenced 2026-05-25**: `https://universe.roboflow.com/university-bswxt/substation-eobt2`
- **Alternative license string claimed at ADR drafting (2026-05-25)**: "Public Domain". **CORRECTED 2026-05-26 (per the 61st audit-doc follow-up)**: this claim was UNVERIFIED at the time it was written. Re-verification on 2026-05-26 found **no license field visible on the Roboflow Universe host page** (verified via operator browser check on 2026-05-26; compliance agent's WebFetch also returned 403 because Roboflow Universe is a dynamically-rendered React SPA). **The Roboflow `university-bswxt/substation-eobt2` corpus therefore FAILS ADR-0008 §Criterion 3** ("license explicit on publication-host landing page") and is **REJECTED as a stronger-held-out candidate** until either (a) the uploader publishes a license tag on the page, OR (b) operator IT lead obtains a written license grant via author-contact, OR (c) a substitute corpus emerges. This withdrawal mirrors the ADR-0009 Stanford pattern — unverified claim at ADR-drafting-time was caught by adoption-time verification discipline.
- **Incumbent candidate re-verification verdicts (2026-05-25, per compliance agent's WebSearch + WebFetch pass)**: Candidates 1 (EPRI public), 2 (SciDB / T-IR11 / arXiv 2311.11214), 4 (NIST/IEEE PES), 5 (FLIR ADAS) ALL FAIL ADR-0004 §3 license-explicit-on-host-page Criterion as of 2026-05-25. Documented in the 47th audit-doc follow-up.
- **Cross-references to selection criteria from ADR-0004**:
  - Criterion 1 (sample size) ≥ 5000 PAIR samples for `thermal_anomaly_detector` is NOT applicable to `component_classifier`; the head's training contract is per-crop multiclass classification, not per-pair regression. ADR-0007 implicitly establishes the `component_classifier` floor as ≥ 100 samples per class across the represented platform classes (per the cv-ml readiness assessment's GWHD/plant_count analogue).
  - Criterion 2 (annotation completeness) SATISFIED: HuggingFace AndrzejDD ships with per-image equipment-class labels matching the head's training contract.
  - Criterion 3 (license compatibility) SATISFIED: Apache-2.0 is permissive + explicit on host page.
  - Criterion 4 (BCSI/CEII pathway) SATISFIED at the public-distribution level; operator IT lead spot-check at step 3 of the integration plan confirms anonymisation.
  - Criterion 5 (SOC 2 / ISO 27001 for commercial vendors) APPLICABLE to HuggingFace Inc. — operator IT lead verifies SOC 2 Type 2 at adoption moment per `compliance/frameworks/supplier_relationships.md` §4.1 step 3.
  - Criterion 6 (cost cap ≤ USD 50,000) SATISFIED: no cost (free dataset).
  - Criterion 7 (held-out-site validation) DEFERRED to a future `-shadow` workstream; `component_classifier-0.2.0-candidate` stays at `-candidate` per the cv-ml hard rule.
  - Criterion 8 (NDAA / supplier-relationships §3.1 alignment) NOT APPLICABLE — HuggingFace AndrzejDD is not collection-equipment-traceable to a specific drone vendor.

---

## Cross-references

- **Framework ADR**: `docs/adr/ADR-0004-substation-thermal-anomaly-real-data-adoption.md` (this ADR lands the Stage 1 selection ADR-0004 deferred for the `component_classifier` head; the `thermal_anomaly_detector` deferral remains in force).
- **Companion format ADR**: `docs/adr/ADR-0002-substation-thermal-anomaly-dataset-format.md` (the per-`.npz` tile contract this ADR builds on for the adapter output; same `image` + `class_id` schema as the synthetic v1 corpus).
- **Agriculture precedent ADR**: `docs/adr/ADR-0006-gwhd-adoption.md` (the precedent for what a Stage 1 first-real-data selection ADR looks like + same promotion-rule pattern).
- **Solar precedent ADR**: `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md` (MIT-licensed IRSAD adoption; second precedent for license + provenance + adapter discipline).
- **Sibling-domain ADR**: `docs/adr/ADR-0005-agriculture-plant-counter-real-data-adoption.md` (analogous candidate-framework structure ADR-0007 here is the substation-equivalent Stage 1 selection for).
- **Model card**: `ml/cards/substation/component_classifier.md` — to be updated with the "Pending real-data adoption — Stage 1 HuggingFace AndrzejDD" section under the existing model card's data section.
- **Inference head**: `ml/inference/substation/models/component_classifier.py` (the `ComponentClassifier` class whose `from_pretrained()` default path bumps to `0.2.0-candidate` at follow-up workstream completion).
- **Training scaffold**: `ml/training/substation/component_classifier_train.py` (the loader + training loop the adopted dataset plugs into via `SubstationComponentDataset`).
- **Class taxonomy**: `ml/inference/substation/models/component_classifier.py::ComponentClassifier.CLASS_NAMES` — the 10-class destination the adapter maps HuggingFace's 15 source classes onto.
- **IP framework**: `compliance/frameworks/intellectual_property.md` §4.2 (the training-data IP row populated at follow-up workstream completion; Apache-2.0 license inventory row §3.1 already covers the license class via the existing `streamlit` / `opencv-python` / `pip-audit` rows).
- **Supplier-relationships framework**: `compliance/frameworks/supplier_relationships.md` §4.1 universal High-risk criteria; the HuggingFace Inc. supplier-register row is created at follow-up workstream completion with `category = "Training-data source (community-distributed)"`.
- **Audit-doc follow-up**: `docs/compliance/regulatory-threshold-audit-2026-05-22.md` 47th follow-up (this ADR's drafting workstream) + a future 48th follow-up (the actual training run + model-card update).
