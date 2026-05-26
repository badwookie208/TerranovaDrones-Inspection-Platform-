# ADR-0014: Agriculture plant_counter Stage 2 — candidate framework

- **Status**: Proposed
- **Date**: 2026-06-06
- **Domain**: Agriculture — `ml/inference/agriculture/models/plant_counter.py` + `ml/training/agriculture/checkpoints/plant_counter-0.2.0-candidate.pt` + `ml/cards/agriculture/plant_counter.md`
- **Decision-makers**: Platform owner; cv-ml agent (training pipeline + density-map regression discipline); compliance agent (training-data IP + CIPSEA / farmer-confidential overlay + supplier-relationships §4.1 onboarding); operator IT lead (per-deployment); per-tenant counsel (where utility-tenant data is the candidate source — Candidate 6 carryover from ADR-0005).

## Honest scope statement — read first

This ADR is the **Stage 2 framework** for the agriculture `plant_counter` head — extending the Stage 1 adoption (ADR-0006, GWHD CC-BY 4.0 adoption, 2026-05-24 + count-aware retraining for the degenerate-MSE fix per the 38th + 40th audit-doc follow-ups) to address the documented operational limitation:

**GWHD is wheat-only.** The 58th-follow-up cross-team eval validated the head on GWHD's `train.csv` + `val.csv` (5,133 images / 29 non-overlapping institutions / 4 continents) — a strong cross-team held-out within wheat. But the platform's intended deployment scope includes **corn / soybean / cotton / sorghum** which the GWHD-trained head cannot handle. The 69th-follow-up's σ-correction rerun (1.4803 → 1.4783 MAE) didn't shift the wheat-only framing.

Stage 2's purpose is to enumerate candidate corpora that would extend coverage beyond wheat — addressing the model card's explicit "honest scope 1: wheat-only" caveat.

**This ADR does NOT make the selection.** Per the framework precedents (ADR-0004 / ADR-0005 / ADR-0008 / ADR-0012 / ADR-0013), the selection requires:

1. **Operator IT lead** onboarding per `compliance/frameworks/supplier_relationships.md` §4.1 — including SOC 2 Type II OR ISO/IEC 27001 attestation for High-risk suppliers (Category 11-adjacent training-data sources).
2. **Platform owner** sign-off on cost and integration roadmap.
3. **Per-tenant counsel** review (where farmer-collected imagery is the candidate — CIPSEA / 7 U.S.C. § 2276 / `farmer_confidential` flow-through is per-tenant).
4. **Compliance agent** sign-off on the License + Authorisation Trail row in `compliance/frameworks/intellectual_property.md` §4.2.

The current `plant_counter-0.2.0-candidate` **stays at `-candidate` regardless of this ADR**. Stage 2 adoption advances toward `-shadow` (which requires held-out-customer-site evaluation per the cv-ml hard rule) but does not bypass it.

**License verification status per candidate is honestly stated as of 2026-06-06 — the WebFetch-verified verbatim license check from the host page (per ADR-0008 §Criterion 3) was NOT performed today**. The 61st-follow-up's Roboflow REJECTED precedent applies: every candidate below must be re-verified at the moment of adoption, NOT relied on from this ADR's 2026-05-23 snapshot (inherited from ADR-0005).

## Context

### Current state — `plant_counter-0.2.0-candidate` posture

Per ADR-0006 + the 58th-follow-up cross-team eval + the 69th-follow-up σ-correction rerun + the 67th-follow-up C1 rename + the 70th-follow-up `from_pretrained` wiring fix + the 71st-follow-up e2e smoke test pass:

- **Training corpus**: GWHD 2021 (5,031 train images per ADR-0006). CC-BY 4.0; multi-team / multi-continent within wheat.
- **In-distribution metrics**: tile MAE = 1.130 (per the count-aware loss fix's restored convergence; ADR-0006 §"Promotion" + the 38th-follow-up degenerate-MSE diagnostic).
- **Cross-team held-out (GWHD train.csv + val.csv)**: tile MAE = 1.4783 (corrected σ=6 per the 69th-follow-up M1+M2 fix; was 1.4803 pre-σ-correction). +0.35 MAE degradation vs in-distribution, 31% relative worse. Per-domain MAE range 0.73 (Arvalis_5 France) → 4.03 (NMBU_1 Norway); systematic UNDER-counting in northern-European sessions.
- **End-to-end orchestrator path**: validated 71st-follow-up — agriculture detect() smoke test returns 1 detection with `model_version=plant_counter-0.2.0-candidate` flowing through; tenant_id + crs preserved.

### Documented limitation — wheat-only

The model card's "Honest scope" section 1 (top of card): **"Wheat-only. Cross-CROP held-out (corn, soy, rice) is a separate workstream — requires a different supervised label distribution and likely a different model anyway."**

The 58th-follow-up's "Both metrics belong in the model card" section explicitly frames this: "Cross-team MAE=1.48 is the realistic floor for 'different-team-but-same-task' deployment scenarios within the **wheat-counting use case**."

Stage 2's target is to either (a) extend the GWHD-trained head to non-wheat crops via additional adoption + transfer learning, or (b) train a separate crop-conditional head per crop type, or (c) reframe the platform's agriculture scope as wheat-focused.

### Why Stage 2 work matters now (2026-06-06)

Three triggers:

1. **76th-follow-up scorecard explicitly identifies agriculture Stage 2 as a HIGH-priority workstream-B item** (alongside substation Stage 2 / ADR-0013 landed yesterday and methane Stage 2 / future ADR).
2. **Workstream B cadence discipline** — yesterday's ADR-0013 framing was "one ADR per day is the right cadence." ADR-0014 today maintains that cadence with agriculture; methane Stage 2 ADR scoped for the next iteration.
3. **Agriculture has triggered NO primary-actor honesty pattern across the 9-day discipline arc** (per the 76th-follow-up scorecard's column 8: "agriculture — none as primary actor"). Stage 2 work is the natural venue to either trigger an honest-negative pattern (if non-wheat coverage fails the way solar's Stage 2 did at 64th) OR validate the discipline architecture catches issues at the per-commit level for agriculture's first substantive adoption beyond Stage 1.

### Why agriculture Stage 2 differs from substation Stage 2

ADR-0013 (substation Stage 2) faced two structural constraints: NERC CIP / FERC CEII regulatory overlay + public-dataset scarcity. Agriculture is differently positioned:

- **CIPSEA / 7 U.S.C. § 2276 applies to USDA NASS-submitted data only**. Most academic + open agricultural datasets are NOT CIPSEA-protected (Agriculture-Vision per ADR-0005 §Candidate 1 analysis).
- **More public datasets exist than substation thermal**. ADR-0005 enumerated 7; ADR-0013 had to enumerate 6 (with several "TBD verification" rows). Agriculture's Stage 2 roster is more verifiable today.
- **Per-tenant farmer-confidential flow-through is the long-term anchor**. Same as ADR-0005 Candidate 6 and ADR-0013 Candidate 6 — per-tenant is where genuine held-out-customer-site evidence ultimately comes from.

### What advancing past wheat-only requires

To extend the head's operational scope, a Stage 2 corpus must provide AT LEAST ONE of:

A. **Non-wheat crop coverage** — image data with crop-specific labels (corn / soybean / sorghum / cotton / rice typical) + supervised count or density annotations.

B. **Multi-crop coverage** — single corpus spanning multiple crops with consistent annotation methodology (rare; usually per-crop datasets).

C. **Held-out-customer-site evaluation** — farmer-collected imagery from a site DIFFERENT from the training corpus's source distribution. This is what gates `-shadow` advancement (cv-ml hard rule).

Ideally a single corpus delivers all three. In practice (per ADR-0005's documented landscape):
- **Candidate 1 (Agriculture-Vision)**: broad US farmland coverage but NO plant-count annotations; provides representation-learning pre-training, not direct supervision.
- **Candidate 4 (TasselNet / MTC / MTC-UAV)**: maize-tassel-counting datasets — perfect for late-season corn but NOT V3-V8 stand-count (the model card's primary use case).
- **Candidate 6 (per-tenant)**: the only path likely to deliver A + C in one corpus, but requires per-tenant DPA + commercial agreement.

---

## Decision

**TO BE MADE — this ADR documents Stage 2 candidate options and selection criteria. The selection itself awaits operator IT lead onboarding, platform owner cost approval, per-tenant counsel review (where farmer-sourced), and compliance sign-off.**

### Candidate dataset roster (Stage 2; 2026-06-06 snapshot inherited from ADR-0005)

| # | Source | Crop coverage | License (ADR-0005 snapshot 2026-05-23) | Gap closure | Re-verification status (2026-06-06) |
|---|---|---|---|---|---|
| 1 | **Agriculture-Vision** (Intelinair / UIUC) | US farmland; segmentation classes not crop-typed | Research-only by default; commercial requires Intelinair agreement | A — broad-crop; **NO plant-count annotations** — needs adaptation | ⚠ Re-verify Intelinair terms-of-use PDF (research vs commercial split unchanged?) at adoption |
| 2 | **TerraSentia derivatives** (EarthSense / UIUC AIFARMS) | Under-canopy + UAV; primarily maize | Per-publication; no consolidated open dataset | A (maize-specific subsets) | ⚠ Per-paper outreach required; commercial corpus exists with EarthSense but not redistributable |
| 3 | **GWHD (Stage 1, existing)** | Wheat only | CC-BY 4.0 (verified verbatim 2026-05-23) | None — Stage 1 baseline | ✓ Verified at Stage 1 |
| 4 | **TasselNet / MTC / MTC-UAV** (HUST / Cao et al.) | Maize tassels (late-season) | Per-author terms | A (maize, late-season only) | ⚠ Per-author contact required for commercial use; MTC and MTC-UAV may have different posture |
| 5 | **Plant Phenotyping Datasets** (Aberystwyth + MSU-PID) | Controlled-environment, multi-modal | Per-dataset terms | Limited UAV-overhead — primarily greenhouse | ⚠ Per-dataset re-check; UAV-overhead components likely insufficient |
| 6 | **Per-tenant operator-collected farmer-confidential UAV imagery + ground-truth counts** | Per-tenant; depends on operator's portfolio (typically corn/soy for US Midwest) | Per-tenant proprietary; DPA addendum flow-through | A + C (held-out-site) | Per-tenant — DPA addendum + NDA at deployment time |
| 7 | **Continued synthetic augmentation** (extension of `scripts/generate_agriculture_plant_counter_synthetic_dataset.py`) | Procedurally-generated; crop-type can be parameterised | Platform-owner copyright | A (synthetic crop coverage) — NOT C | Generator-bounded; ADR-0003 generator extension |

### Selection criteria (Stage 2-specific)

A Stage 2 candidate is ADOPTABLE if it satisfies ALL of:

1. **License explicit on host page** (per ADR-0008 §Criterion 3). The WebFetch-verified verbatim license text must be quotable.
2. **Phase A file-format inspection passes** (per ADR-0011 §Step 1; Stanford withdrawal precedent). Per-image bbox OR per-image count OR per-image density-map annotations at minimum. **Candidate 1 will need an adaptation step** since it has segmentation masks, not count annotations.
3. **Working agreement #4 (model_version + CRS recorded)** is preservable through the adaptation pipeline.
4. **Compliance agent sign-off** on the IP framework §4.2 row.
5. **Operator IT lead** completes the per-source onboarding per `compliance/frameworks/supplier_relationships.md` §4.1.

**Additional crop-coverage criteria**:

6a. **Crop-type identifiable at the image or tile level** — either explicitly labelled OR derivable from the data source (e.g., a single-crop dataset like TasselNet has crop_type implicit at the corpus level).
6b. **Instance count per target crop ≥ 1,000 tiles** for the head to learn crop-specific density-map distributions. Below this threshold the head likely overfits.
6c. **Per-tile invariant `round(sum(density)) == plant_count_gt`** preserved (per ADR-0003 §Output schema). Adapter responsibility.

**Additional held-out-customer-site criteria (for Candidate 6 + paired adoptions)**:

6d. **Source distribution distinct from the training corpus**. Per-tenant Candidate 6 satisfies this by construction. Paired adoption of two of Candidates 1-5 satisfies if the second is held out from training.

### Integration plan (if a candidate is selected)

Mirrors ADR-0007 + ADR-0013 + the 65th-follow-up post-fix discipline:

1. **Phase A inspection**: operator IT lead fetches metadata; verifies file format, annotations, license verbatim, crop coverage, taxonomy mapping. **STOP if dataset is segmentation-only without adaptation plan** (Stanford precedent for ground-truth-only-without-imagery).
2. **License + IP framework §4.2 row update**: compliance agent updates with verbatim license + attribution + supplier-relationships §4.1 onboarding completion.
3. **Adapter authoring**: mirror `scripts/adapt_gwhd_to_npz.py`. Produce tile_*.npz with `{input: float32[3,H,W], density: float32[1,H,W], plant_count_gt: int64, crop_type: str}` (`crop_type` is the Stage 2 addition to ADR-0003's schema; per-tile invariant preserved). **MANIFEST.json with full provenance** including the Stage 2 crop-type.
4. **Adapter discipline lessons carried forward** (per 65th + 69th + 70th-follow-up retro reviews):
   - Import constants by SYMBOL not by VALUE (M2 lesson). Use `SIGMA_PX_DEFAULT` from the adapter; do NOT hardcode density-map σ in eval scripts (69th M1+M2 fix lesson).
   - Promotion gate with MAE floor (69th M3 fix lesson) — the canonical trainer must refuse to write `0.X.0-candidate.pt` when best-epoch MAE doesn't beat the predict-zero baseline.
   - Promote diagnostic `.pt` siblings under `*-diagnostic-*.pt` suffix, NOT `*-candidate-*.pt` (67th C1 fix lesson).
5. **Trainer authoring**: mirror `scripts/train_agriculture_plant_counter_gwhd.py`. Gate-aware best-checkpoint selection. Promotion floor matched to the crop-specific baseline (predict-zero MAE = E[gt_count_per_tile] per crop).
6. **`detect.py` wiring**: `PlantCounter.from_pretrained()` already in place per the 70th-follow-up Critical fix. Stage 2 adoption likely updates the canonical checkpoint path; the orchestrator's `_construct_head` doesn't change unless a NEW head class lands (e.g., a crop-conditional model — see Alternative D).
7. **Smoke test extension**: `scripts/smoke_test_detect_e2e.py` already covers agriculture. Stage 2 adoption may add per-crop smoke tests if a crop-conditional head lands (else the existing single smoke test exercises the candidate-stage discipline correctly).
8. **Candidate-promotion checklist**: every section satisfied per `docs/templates/candidate-promotion-checklist.md`. Reviewer agent run; preserved at `docs/reviews/agriculture-promotion-review-<DATE>.md` (per the 65th-follow-up retroactive precedent which set the post-Stage-1 promotion-review pattern).
9. **Audit-doc follow-up**: records the adoption, license verification, Phase A outcome, training metrics, promotion gate result, and (if applicable) the new honesty-pattern triggers — particularly noting if Stage 2 triggers agriculture's FIRST primary-actor honesty pattern per the 76th-follow-up scorecard's gap.
10. **`_version.py` registry update**: bump per stage progression (0.2.0 → 0.3.0 typical for new corpus; `-diagnostic-*` siblings for ablations).

### Promotion to `-shadow` (out of scope for this ADR)

Same constraint as ADR-0013: Stage 2 adoption produces a new `-candidate`. **Advancement to `-shadow` still requires held-out-customer-site evaluation**, achievable via Candidate 6 OR pairing Candidates 1-5 such that one is held out from training.

The 58th-follow-up's GWHD `train.csv + val.csv` cross-team is INSUFFICIENT for `-shadow` — it's cross-team but still within the GWHD corpus's source distribution. Stage 2 paired adoption gets us closer; per-tenant Candidate 6 gets us there.

---

## Consequences

### Positive

- **Crop coverage gap closes** if Candidates 1/2/4/6/7 ship — the head moves from wheat-only to wheat + at-least-one-other-crop.
- **Agriculture triggers its first primary-actor honesty pattern** (per 76th-follow-up scorecard column 8) — Stage 2 is the natural venue: either an honest-negative if a non-wheat corpus fails the way solar Stage 2 did at 64th, or validation that the discipline architecture catches issues at the per-commit level for agriculture's first substantive adoption beyond Stage 1.
- **Discipline framework validates against agriculture-specific work** — candidate-promotion checklist + smoke test discipline gain their second real Stage-2 exercise (after substation per ADR-0013).
- **`-shadow` becomes addressable** via Candidate 6 OR paired Candidates 1-5 adoptions.

### Negative

- **Public-corpus coverage of non-wheat crops is uneven**. Candidate 1 (Agriculture-Vision) has NO count annotations; Candidate 2 (TerraSentia) has no consolidated public dataset; Candidate 4 (TasselNet) is maize-tassel only (wrong growth stage for stand-count); Candidate 5 (PPD) is primarily controlled-environment. Per-tenant Candidate 6 is the realistic path to genuine non-wheat coverage.
- **Crop-conditional head architecture may be needed**. The current `PlantCounter` head is a single density-map regressor with no crop conditioning. Multi-crop training may require: (a) crop-conditional input (additional channel/embedding), (b) per-crop fine-tuning from a wheat-pretrained base, or (c) separate heads per crop with a dispatch layer in the orchestrator. Option (c) is the cleanest discipline-wise (mirrors the substation modality dispatch pattern) but requires substantial code work.
- **Cost compounds across multiple adoptions** if no single corpus delivers multi-crop coverage. ADR-0013 noted the same trade-off for substation.

### Mitigating actions

- **Start with Candidate 1 (Agriculture-Vision) as representation-learning pre-training**, then fine-tune on Candidate 6 operator-labelled tiles. Per ADR-0005 §Candidate 1 analysis: "treat Agriculture-Vision as pre-training data for representation learning and fine-tune on Candidate 6 operator-labelled tiles." This bypasses the no-count-annotations limitation by using Agriculture-Vision for feature learning, not for supervision.
- **Treat Candidate 6 as the long-term anchor** (same as ADR-0013). Per-tenant operator-collected farmer-confidential UAV imagery + ground-truth counts is the genuine path to `-shadow`.
- **Candidate 7 (synthetic with field-condition randomisation) is the immediate fallback** for crop coverage extension while public-corpus adoptions are in flight. The synthetic generator can ship per-crop pseudo-imagery with platform-controlled instance counts. Same `-candidate` ceiling discipline per ADR-0002.

---

## Alternatives considered

### A. Stay at Stage 1 (wheat-only); document the limitation as a permanent platform constraint

**Rejected**. The model card already documents wheat-only as a known limitation. Permanently scoping the platform to wheat would be operationally limiting and out-of-line with the platform's multi-crop branding. Stage 2 forward-looking work keeps the door open.

### B. Skip framework ADR; jump to a specific selection ADR (e.g., ADR-0014a Agriculture-Vision adoption)

**Rejected**. Per the framework-then-selection split discipline (precedent ADR-0008 → ADR-0011; ADR-0004 → ADR-0007; ADR-0005 → ADR-0006). Skipping the framework would repeat solar's ADR-0001 conflation that ADR-0012 retroactively documented as structural inconsistency.

### C. Author all remaining domain Stage 2 frameworks today (methane + agriculture)

**Rejected for today** — same rationale as ADR-0013's Alternative C. One ADR per day is the right cadence. Methane Stage 2 ADR scoped for next iteration.

### D. Crop-conditional head architecture (new model class)

**Deferred to the actual Stage 2 adoption commit, not this framework ADR**. Whether to ship a crop-conditional head depends on which candidate(s) are selected. If Stage 2 adoption pulls Candidate 1 + Candidate 6 (multi-crop training), a crop-conditional architecture is likely. If Stage 2 pulls Candidate 4 (maize-only fine-tune from wheat-pretrained base), per-crop fine-tuning suffices. The architecture decision belongs at adoption time, not framework time.

---

## Verification

After Stage 2 adoption lands:

1. **Importability**: `python -c "from ml.inference.agriculture import detect, AgricultureDetection, MODEL_VERSION_REGISTRY"` succeeds.
2. **Candidate-promotion checklist**: every section in `docs/templates/candidate-promotion-checklist.md` satisfied. Reviewer agent run; output preserved at `docs/reviews/agriculture-promotion-review-<DATE>.md`.
3. **Smoke test**: `python scripts/smoke_test_detect_e2e.py` produces `SILENT_EXC (candidate): 0` for the agriculture dispatch path. If a crop-conditional head lands, per-crop smoke tests added.
4. **Model card refresh**: Stage 2 section above the historical Stage 1 (per the 67th-follow-up MS1 fix's superseded-section pattern). New per-crop metrics + honest scope. Wheat-only caveat updated to reflect the new crop coverage.
5. **IP framework §4.2 update**: new row(s) added per candidate adopted.
6. **Audit-doc follow-up entry**: documents the adoption per the per-follow-up template. **Particular note** if Stage 2 triggers agriculture's first primary-actor honesty pattern.
7. **`_version.py` registry update**: per stage progression.
8. **ADR-0006 cross-reference update**: ADR-0006 (Stage 1 GWHD selection) gains a "Status superseded for non-wheat scope by ADR-0014's selected candidate" cross-reference at adoption time.

---

## Cross-references

- ADR-0005: agriculture framework (the 7-candidate roster this ADR re-frames as Stage 2).
- ADR-0006: agriculture Stage 1 GWHD selection.
- ADR-0013: substation Stage 2 framework (yesterday's analog).
- 58th-follow-up: GWHD train.csv + val.csv cross-team eval (the wheat-only operational documentation).
- 67th-follow-up: agriculture retroactive review (C1 + M3 lessons carried into this ADR's integration plan).
- 69th-follow-up: σ-correction rerun (M1+M2 lesson carried into adapter constants-by-symbol discipline).
- 70th + 71st follow-ups: detect.py from_pretrained wiring + e2e smoke test discipline.
- 75th + 76th follow-ups: stage-aware smoke discipline + scorecard refresh identifying this ADR as workstream-B priority.

---

## Honest scope reminder

**This ADR is a framework, not a selection. It is the discipline framework for forward-looking agriculture Stage 2 work, not a commitment to any specific candidate.** The 2026-06-06 snapshot reflects ADR-0005's inherited 2026-05-23 verification state; per-deployment re-verification at the moment of adoption is mandatory.

**The current `plant_counter-0.2.0-candidate` stays at `-candidate` regardless of this ADR.** Stage 2 adoption advances toward `-shadow` but does not bypass the cv-ml hard rule's held-out-customer-site requirement.

**No code changes, no registry changes, no metric shifts in this commit.** The ADR is the deliverable. Same discipline as ADR-0013 yesterday.
