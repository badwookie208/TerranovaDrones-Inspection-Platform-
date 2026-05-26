# ADR-0013: Substation component_classifier Stage 2 — candidate framework

- **Status**: Proposed
- **Date**: 2026-06-05
- **Domain**: Electrical substation — `ml/inference/substation/models/component_classifier.py` + `ml/training/substation/component_classifier_train.py` + `ml/cards/substation/component_classifier.md`
- **Decision-makers**: Platform owner; cv-ml agent (training pipeline + multi-modality dispatch); thermography agent (radiometric vs photometric input contract); compliance agent (training-data IP, NERC CIP / FERC CEII flow-through, supplier-relationships §4.1 onboarding); operator IT lead (per-deployment); per-tenant counsel (where utility-tenant data is the candidate source).

## Honest scope statement — read first

This ADR is the **Stage 2 framework** for the substation `component_classifier` head — extending the Stage 1 adoption (ADR-0007, AndrzejDD HuggingFace corpus, 2026-05-25) to address two operational gaps surfaced during the 67th-follow-up retroactive review:

1. **3 of 10 platform classes have ZERO source coverage** in the AndrzejDD corpus: `bushing`, `transformer_radiator`, `conductor`. The Stage 1 head is at-or-near-random on those classes per the MANIFEST + model card honest scope caveat.
2. **Thermal vs luminance modality mismatch**. AndrzejDD ships visible RGB images that the adapter converts to ITU-R BT.601 luminance. The platform's substation orchestrator dispatches on three modalities (`thermal_radiometric`, `uv_corona`, `visual_rgb`); the trained `0.2.0-candidate` checkpoint is wired through the `visual_rgb` path (correctly, with the 72nd-follow-up RGB→luma orchestrator fix). The `thermal_radiometric` path uses the same checkpoint on thermal °C input — which the 74th-follow-up smoke test documented as scaffold-mode behavior (the model accepts the input but the learned features don't apply).

Stage 2's purpose is to enumerate candidate corpora that would close one or both gaps: **expand class coverage to 10-of-10 AND/OR adopt a thermal-trained head for the `thermal_radiometric` dispatch path.**

**This ADR does NOT make the selection.** Per the framework precedents (ADR-0004 / ADR-0005 / ADR-0008 / ADR-0012), the selection requires:

1. **Operator IT lead** onboarding per `compliance/frameworks/supplier_relationships.md` §4.1 — including SOC 2 Type II OR ISO/IEC 27001 attestation for High-risk suppliers.
2. **Platform owner** sign-off on cost and integration roadmap.
3. **Per-tenant counsel** review (where utility-tenant-collected imagery is the candidate — BCSI / CEII implications are per-tenant).
4. **Compliance agent** sign-off on the License + Authorisation Trail row in `compliance/frameworks/intellectual_property.md` §4.2.

The current `component_classifier-0.2.0-candidate` **stays at `-candidate` regardless of this ADR**. Stage 2 adoption advances toward `-shadow` (which requires held-out-customer-site evaluation per the cv-ml hard rule) but does not bypass it.

**License verification status per candidate is honestly stated as of 2026-06-05 — but the WebFetch-verified verbatim license check from the host page (per ADR-0008 §Criterion 3) was NOT performed today**. The 61st-follow-up's Roboflow REJECTED precedent applies: every candidate below must be re-verified at the moment of adoption, NOT relied on from this ADR's snapshot.

## Context

### Current state — `component_classifier-0.2.0-candidate` posture

Per ADR-0007 + the 67th-follow-up retroactive review + the 72nd-follow-up RGB→luma orchestrator fix:

- **Training corpus**: HuggingFace `AndrzejDD/15-class-Substation-Equipment` — 5,023 train + 601 val images; 144,709 train + 17,334 val bboxes after dedup-fix on case-insensitive glob. Apache-2.0 verified verbatim on host page on 2026-05-25.
- **Class mapping**: 15 source classes → 10 platform classes per the adapter's `SOURCE_TO_PLATFORM_CLASS`. `disconnect_switch` absorbs 6 of 15 source classes (Open/Closed/Tandem×2/Fuse/Tripolar).
- **In-distribution metrics**: val_top1 = 0.9768; balanced_acc over 6 covered classes = 0.9597.
- **Cross-distribution held-out**: 60th-follow-up cross-split eval on test.zip (same upload, random split — NOT cross-team / cross-site).
- **Three zero-coverage classes**: `bushing`, `transformer_radiator`, `conductor`. The Stage 1 head is at-or-near-random on these.
- **Single-channel luminance input**. The trained weights work on the `visual_rgb` dispatch path (with the 72nd-follow-up RGB→luma conversion). The `thermal_radiometric` path uses the same checkpoint on thermal °C input — orchestrator runs cleanly (74th-follow-up smoke test PASS) but the learned features don't apply to thermal physical units.

### Why Stage 2 work matters now (2026-06-05)

Three triggers:

1. **76th-follow-up scorecard explicitly identifies this as the HIGH-priority next workstream**. Substation's operational gaps (3 zero-coverage classes + thermal modality) are the most documented across the four domains.
2. **The discipline architecture closure (66th-76th follow-ups) requires substantive forward-looking work to validate the framework's value beyond the 9-day arc that built it.** Workstream B kickoff is the explicitly-recommended next step.
3. **The candidate-promotion checklist (workstream C; landed 70th + refined 73rd + 75th) will exercise its full discipline on any Stage 2 adoption commit** — `from_pretrained` wiring, single-source-of-truth constants, gate-aware promotion, e2e smoke test discipline. Stage 2 adoption is the test case the framework was designed to support.

### Why substation Stage 2 is uniquely constrained

The same regulatory layers documented in ADR-0004 apply:

- **NERC CIP-011-3 BCSI** — utility-collected substation imagery defaults to BCSI; per-tenant DPA addendum is the legal route.
- **CIP-004-7 Personnel & Training** — training data inherits BCSI provenance; the model card propagates `nerc_cip_classification` end-to-end.
- **FERC CEII per 18 CFR § 388.113** — overlays BCSI for imagery that identifies a bay AND reveals component condition.

These layers explain why **public substation thermal datasets are scarce**. Most live in utility internal systems; public corpora are academic-scale + smaller + frequently lack NETA tier ground-truth labels.

### What advancing past Stage 1 requires

To close the documented gaps, a Stage 2 corpus must provide AT LEAST ONE of:

A. **Class coverage extension** — instances of `bushing`, `transformer_radiator`, and/or `conductor` with bounding box annotations.

B. **Thermal modality coverage** — radiometric thermal images (LWIR ~7-13 µm) of substation components, allowing a thermal-input head to train against the same 10-class taxonomy.

C. **Held-out-site evaluation** — bays/sites distinct from the AndrzejDD corpus's distribution, addressing the cv-ml hard rule that gates `-shadow` advancement.

Ideally a single corpus delivers all three. In practice (per the public-dataset scarcity above) Stage 2 may require multiple candidates adopted in parallel — one for class coverage, one for thermal, one for held-out site.

---

## Decision

**TO BE MADE — this ADR documents the candidate options and selection criteria. The selection itself awaits operator IT lead onboarding, platform owner cost approval, per-tenant counsel review (where utility-sourced), and compliance sign-off.**

### Candidate dataset roster (2026-06-05 snapshot, NOT WebFetch-verified today)

| # | Source | Modality | License (snapshot) | Gap closure | Verification status |
|---|---|---|---|---|---|
| 1 | **AndrzejDD (Stage 1, existing)** | RGB → luma | Apache-2.0 (verified verbatim 2026-05-25) | None — Stage 1 baseline | ✓ Verified at Stage 1 |
| 2 | **HuggingFace search: `substation thermal` / `substation inspection thermal`** | Thermal LWIR (target) | TBD per candidate | B (thermal); possibly A | ⚠ NOT verified — operator IT lead must enumerate + verify each candidate |
| 3 | **Academic publication-accompanying substation thermal datasets** (e.g., journal supplementary data from substation thermal inspection ML papers) | Thermal LWIR | TBD per publication | B (thermal); possibly A | ⚠ NOT verified — typically requires per-paper outreach + supplementary download |
| 4 | **EPRI Substation Equipment Inspection Imagery** (analog to EPRI Distribution Inspection Imagery; existence to be verified) | TBD — likely RGB; thermal subset possible | EPRI member-only typical; commercial license available | A (class coverage; EPRI taxonomy may differ from platform's 10-class) | ⚠ NOT verified — operator IT lead must contact EPRI directly per the ADR-0004 Candidate 1 precedent |
| 5 | **IEEE PES Substation Equipment Benchmarks** (referenced as long-term target in ADR-0007 §"Eval data") | TBD | IEEE typical (member access + standards-licensing-terms apply) | A + B (depending on benchmark scope) | ⚠ NOT verified — IEEE PES committee outreach required |
| 6 | **Per-tenant operator-collected utility O&M thermal imagery** | Per-tenant thermal LWIR (FLIR / Workswell / Teledyne typical) | Per-tenant proprietary — DPA addendum flow-through | A + B + **C (held-out-site)** | Per-tenant — DPA addendum + commercial NDA at deployment time |
| 7 | **Continued synthetic augmentation** (extension of `scripts/generate_substation_component_synthetic_dataset.py`) | Procedurally-generated; thermal pseudo-imagery possible | Platform-owner copyright | A (extend taxonomy to all 10 classes including the 3 zero-coverage) — NOT B (synthetic ≠ real thermal physics) | Generator-bounded; no external dependency |

### Selection criteria

A Stage 2 candidate is ADOPTABLE if it satisfies ALL of:

1. **License explicit on host page** (per ADR-0008 §Criterion 3; Roboflow precedent). The WebFetch-verified verbatim license text must be quotable. Forms requiring institutional-email-only access (PVEL-AD precedent in ADR-0012 §Rejected) are DEFERRED.
2. **Phase A file-format inspection passes** (per ADR-0011 §Step 1; Stanford withdrawal precedent). The dataset's structure must match what the platform consumes (per-image bbox annotations OR per-image classification labels at minimum).
3. **Working agreement #4 (model_version + CRS recorded)** is preservable through the adaptation pipeline.
4. **Compliance agent sign-off** that the IP framework §4.2 row can be populated truthfully with license + authorisation trail + attribution.
5. **Operator IT lead** completes the per-source onboarding per `compliance/frameworks/supplier_relationships.md` §4.1.

**Additional thermal-specific criteria (for Candidates 2-3 + thermal subset of 6)**:

6a. **Radiometric thermal** (°C per-pixel) — NOT colorized JPEG. The ComponentClassifier head currently consumes single-channel float32; thermal corpus must be convertible to that contract.
6b. **NETA-tier ground-truth where applicable** — required for `thermal_anomaly_detector` advancement (ADR-0004 Candidate 4); not required for `component_classifier` (component identification doesn't require severity tiers).

**Additional class-coverage criteria (for Candidates 2-3-4-5 + class-coverage subset of 6-7)**:

6c. **Instance count per class ≥ 100** for the three zero-coverage classes (`bushing`, `transformer_radiator`, `conductor`). Below this threshold the head will overfit on the limited instances; the ADR-0007 promotion gate (balanced_acc ≥ 0.30 over covered classes; reachable_classes ≥ 6) needs to be re-derived for 10 covered.

### Integration plan (if a candidate is selected)

Mirrors the ADR-0007 integration plan structure with Stage-2-specific additions:

1. **Phase A inspection**: operator IT lead fetches dataset metadata (per Stanford withdrawal lesson; ADR-0011 §Step 1). Verify file format, bbox/label structure, license verbatim, taxonomy mapping. **STOP if dataset is ground-truth-only or modality-mismatched** (Stanford precedent).
2. **License + IP framework §4.2 row update**: compliance agent updates the table with verbatim license text + attribution + supplier-relationships §4.1 onboarding completion confirmation.
3. **Adapter authoring**: mirror `scripts/adapt_huggingface_andrzejdd_to_npz.py` shape — produce tile_*.npz with class_id integers indexed against `ComponentClassifier.CLASS_NAMES` + `MANIFEST.json` with full provenance.
4. **Adapter discipline lessons carried forward** (per the 67th-follow-up retroactive review):
   - Use `set` + `Path.resolve()` dedup for case-insensitive globs (NTFS bug).
   - Derive class lists from a single `SOURCE_TO_PLATFORM_CLASS` mapping; NO hardcoded magic-int tuples downstream (MS2 lesson).
   - Promote any cross-script helpers (e.g., `rgb_to_luminance`) to public names (`_` prefix is brittle).
5. **Trainer authoring**: mirror `scripts/train_substation_component_huggingface_andrzejdd.py`. Gate-aware best-checkpoint selection (MS3 lesson); promotion floor matched to the new coverage (re-derive balanced_acc threshold for 10-of-10 vs 6-of-10).
6. **`detect.py` wiring**: per the 70th-follow-up Critical fix, the orchestrator must call `Head.from_pretrained()` for the new candidate. If the head's class is unchanged (same `ComponentClassifier`), only the path inside `from_pretrained` updates. If the head requires a thermal-specific variant (analogous to methane's `HyperspectralPlumeDetector` → `HyperspectralPlumeDetectorNeural` switch landed in the 70th-follow-up), a NEW class lands + the orchestrator imports it for the relevant dispatch branch.
7. **Smoke test extension**: add coverage of the new candidate path to `scripts/smoke_test_detect_e2e.py`. Verify `SILENT_EXC (candidate): 0` per the 73rd + 75th-follow-up discipline.
8. **Candidate-promotion checklist**: every section must be satisfied per `docs/templates/candidate-promotion-checklist.md`. Reviewer agent run before merge. Model card updated with new metrics + honest scope caveats.
9. **Audit-doc follow-up**: record the adoption, license verification, Phase A outcome, training metrics, promotion gate result, and (if applicable) the new honesty-pattern triggers.
10. **`_version.py` registry update**: bump to next minor or patch version per the platform's stage progression (0.2.0 → 0.3.0 typical for a new corpus; 0.2.0a-baseline / -diagnostic suffixes for ablations per the 64th + 65th follow-up patterns).

### Promotion to `-shadow` (out of scope for this ADR)

Stage 2 adoption produces a new `-candidate` checkpoint. **Advancement to `-shadow` still requires held-out-customer-site evaluation per the cv-ml hard rule** — which means Candidate 6 (per-tenant operator-collected) OR a corpus that includes data from a substation site DIFFERENT from the training corpus's source distribution.

The 60th-follow-up's test.zip cross-split is INSUFFICIENT — same upload, random split. Stage 2 Selection of Candidates 2/3/4/5 alone does not advance the head past `-candidate`. Stage 2 Selection of Candidate 6 OR pairing two of Candidates 2-5 (one for training, one for held-out site) is the path to `-shadow`.

---

## Consequences

### Positive

- **Class coverage gap closes** if Candidates 2/3/4/5/7 ship — the head moves from 6-of-10 covered to 10-of-10 or near-10.
- **Thermal modality gap closes** if Candidates 2/3/6 ship with radiometric thermal — the `thermal_radiometric` dispatch path becomes operationally meaningful (currently scaffold-mode per the 74th-follow-up).
- **Held-out-site gate** becomes addressable via Candidate 6 OR Candidates 2-5 paired adoptions.
- **Discipline framework validates against substantive engineering work** — the candidate-promotion checklist + smoke test discipline gain their first real Stage-2 exercise.
- **The platform's substation domain reaches parity with methane** (Stage 1 + cross-instrument held-out evidence in EMIT, 57th-follow-up). Substation Stage 2 adoption produces analogous structural completion.

### Negative

- **Public-dataset scarcity is the dominant blocker**. ADR-0004's Negative consequences carry forward: most substation imagery is in utility internal systems under CIP-004-7 authorisation gates. The 4-5 public candidate slots may yield only 1-2 actual adoptions, with the rest requiring per-tenant adoption.
- **Thermal corpus may not exist publicly**. Per ADR-0004 §"Public-dataset scarcity is the second-order consequence", no public NETA-tier substation thermal corpus has been identified. Thermal modality may require synthetic augmentation (Candidate 7) until per-tenant data lands.
- **Class-coverage extension may require multiple adoptions** if no single corpus covers all 3 zero-coverage classes. Multi-source adoption has compounding license/Phase-A/integration costs.
- **`thermal_radiometric` dispatch path may need a new head class** (analogous to methane's neural variant) if the AndrzejDD-trained ComponentClassifier weights don't transfer to thermal °C input — empirically expected per the 74th-follow-up's observation that learned features don't apply across luminance vs thermal physical units. This is a substantial code change.

### Mitigating actions

- **Start with Candidate 2 (HuggingFace thermal search)** as the cheapest first-pass. If results yield a permissively-licensed thermal substation corpus, the adoption pathway is clearest. If not, escalate to Candidates 3-4-5 in parallel.
- **Treat Candidate 6 as the long-term anchor**. Per ADR-0004's precedent, the per-tenant data path is the most-realistic path to genuine held-out-site evaluation. Stage 2's public-corpus adoptions are bridges; per-tenant is the destination.
- **Synthetic augmentation (Candidate 7) is the fallback for class coverage**. The synthetic generator can ship the 3 missing classes with platform-controlled instance counts. Per ADR-0002's discipline, this stays at `-candidate` because synthetic ≠ real; but it closes the immediate at-or-near-random problem for those classes pending real-data adoption.

---

## Alternatives considered

### A. Stay at Stage 1; defer Stage 2 indefinitely

**Rejected**. The 67th-follow-up retroactive review documented the 3-class + thermal gaps as load-bearing model-card caveats. The platform's discipline framework requires that documented gaps have forward-looking work paths; deferring indefinitely would let the gaps drift.

### B. Skip the framework ADR; jump straight to a specific adoption ADR

**Rejected**. Per the discipline pattern (ADR-0008 framework → ADR-0011 selection for methane; ADR-0004 framework → ADR-0007 selection for substation Stage 1; ADR-0005 framework → ADR-0006 selection for agriculture), the framework-ADR + selection-ADR split is the working discipline. Solar's ADR-0001 conflation of both was retroactively documented as a structural inconsistency in ADR-0012; this ADR avoids repeating that.

### C. Author ALL THREE remaining domain Stage 2 frameworks today (substation + agriculture + methane)

**Rejected for today**. Each framework ADR is substantial research-heavy work (per ADR-0012's 200+ lines + multi-candidate enumeration). Authoring all three in one session would inflate the audit-doc + risk the same shallow-by-volume failure mode that the 73rd-follow-up's visible-by-default discipline was designed to prevent. One ADR per day is the right cadence; agriculture + methane Stage 2 frameworks are scoped for future iterations.

### D. Drop the 3 zero-coverage classes from the platform taxonomy

**Rejected**. The 10-class taxonomy is the platform contract for the `component_classifier` head. Dropping classes would (a) require downstream contract changes (`SubstationDetection.component_class` literal allowlist; `tnv/substation_punchlist.py` columns), (b) reduce the head's future advancement ceiling, (c) tell utility tenants "we can't classify your bushings" which is unacceptable for a substation inspection platform. Stage 2 adoption is the better answer.

---

## Verification

After Stage 2 adoption lands (whichever candidate is selected), the discipline framework verifies:

1. **Importability**: `python -c "from ml.inference.substation import detect, SubstationDetection, MODEL_VERSION_REGISTRY"` succeeds.
2. **Candidate-promotion checklist**: every section in `docs/templates/candidate-promotion-checklist.md` is satisfied. Reviewer agent run; output preserved at `docs/reviews/substation-promotion-review-<DATE>.md`.
3. **Smoke test**: `python scripts/smoke_test_detect_e2e.py` produces `SILENT_EXC (candidate): 0` for the candidate's dispatch path. If a new modality path is added, it is included in the smoke test.
4. **Model card refresh**: `ml/cards/substation/component_classifier.md` adds a Stage 2 section above the historical Stage 1 (per the 67th-follow-up MS1 fix's superseded-section pattern). New metrics + honest scope.
5. **IP framework §4.2 update**: new row added with verbatim license + attribution + supplier-relationships §4.1 onboarding confirmation.
6. **Audit-doc follow-up entry**: documents the adoption per the platform's per-follow-up template.
7. **`_version.py` registry update**: per the stage progression conventions.

---

## Cross-references

- ADR-0007: substation Stage 1 component_classifier adoption (AndrzejDD).
- ADR-0004: substation thermal_anomaly_detector framework (parallel discipline; the thermal_anomaly head is a separate workstream from component_classifier).
- ADR-0008: methane framework (template for this ADR's structure).
- ADR-0011: methane hyperspectral Stage 1 adoption (precedent for adopter-side discipline).
- ADR-0012: solar Stage 2 framework (closest analog to this ADR).
- 67th-follow-up: substation retroactive review documenting the 3-class + thermal gaps this ADR addresses.
- 72nd-follow-up: RGB→luma orchestrator fix that the Stage 2 adopters must preserve.
- 73rd + 75th follow-ups: visible-by-default + stage-aware smoke test discipline that Stage 2 adoption must satisfy.
- 76th-follow-up scorecard: identifies this ADR as the HIGH-priority next workstream.

---

## Honest scope reminder

**This ADR is a framework, not a selection. It is the discipline framework for forward-looking substation Stage 2 work, not a commitment to any specific candidate.** The 2026-06-05 verification snapshot reflects what's known at this date; per-deployment re-verification at the moment of adoption is mandatory.

**The current `component_classifier-0.2.0-candidate` stays at `-candidate` regardless of this ADR.** Stage 2 adoption advances toward `-shadow` but does not bypass the cv-ml hard rule's held-out-customer-site requirement.

**No code changes, no registry changes, no metric shifts in this commit.** The ADR is the deliverable.
