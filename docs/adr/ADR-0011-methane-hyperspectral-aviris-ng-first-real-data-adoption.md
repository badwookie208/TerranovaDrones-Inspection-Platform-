# ADR-0011: Methane `hyperspectral_plume_detector` first-real-data adoption — AVIRIS-NG California 2016-2017 (NASA CC0 via ORNL DAAC)

- **Status**: Proposed
- **Date**: 2026-05-25
- **Supersedes**: ADR-0009 (WITHDRAWN 2026-05-25 — Stanford 2024-2025 was ground-truth-only per the 52nd audit-doc follow-up).
- **Domain**: Oil & gas (methane) — `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py` + `ml/cards/oil_gas/methane/hyperspectral_plume_detector.md`. **NO existing trainer at `ml/training/oil_gas/methane/` for the hyperspectral modality** — this ADR commits to authoring one (along with the adapter) as part of the adoption workstream. Architecture commitments from ADR-0010 (per-pixel CNN + learned-threshold baseline + Transformer rejected for Stage 1) carry over **unchanged** — ADR-0010 was explicitly authored as dataset-agnostic.
- **Decision-makers**: Platform owner; cv-ml agent (training pipeline + first neural head implementation); thermography agent (hyperspectral retrieval anchor); compliance agent (License + Authorisation Trail row + EPA OOOOa/OOOOb evidence-of-record flow-through); operator IT lead (per-deployment supplier-relationships §4.1 onboarding).

## Honest scope statement — read first

This ADR is **ADR-0009's re-selection**, drafted same-day (2026-05-25) after ADR-0009's adoption-workstream Phase A inspection found that the Stanford 2024-2025 dataset is ground-truth-only (7,125 files / 2.61 GB of CSVs + sky-camera images + per-event metadata; ZERO satellite scene files). The 52nd audit-doc follow-up documented the withdrawal; the 53rd follow-up documented the AVIRIS-NG license re-verification that this ADR builds on.

**The architecture decision in ADR-0010 — per-pixel CNN + learned-threshold baseline + Transformer rejected for Stage 1 — survives unchanged.** ADR-0010 was authored as **dataset-agnostic** because its commitments are about the head's neural-architecture shape, not the corpus that trains it. Replacing the dataset (Stanford → AVIRIS-NG) does not affect the architecture commitments.

**This ADR is a selection ADR.** Per the ADR-0006/ADR-0007/(withdrawn ADR-0009) precedent, the adoption workstream (adapter authoring + trainer authoring + actual training run + held-out evaluation + model card update + IP framework row + audit-doc follow-up) is a separate larger workstream that does NOT land same-day from ADR-0011. The Stanford-withdrawal lesson applies: **license-passes-Criterion-3 is necessary but NOT sufficient — file-format inspection at adoption time is the second gate.** ADR-0011 commits to honest-scope withdrawal (same posture as ADR-0009) if the adoption-time Phase A inspection finds AVIRIS-NG California's file format doesn't match the platform's `MethaneExtraction.modality = "hyperspectral"` input contract.

## Context

### Current state

Same as ADR-0009 §Context (unchanged by the dataset re-selection):

- `hyperspectral_plume_detector-0.1.0-scaffold` is rule-based per `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py::HyperspectralPlumeDetector`. The body computes `robust_z = (col_density - median) / (MAD * 1.4826)` on a 2-D column-density input map, thresholds at `HYPERSPECTRAL_Z_THRESHOLD` (default 3.0 σ), filters to connected components ≥ `HYPERSPECTRAL_MIN_PIXELS` (default 10 px). No learned parameters. `from_pretrained()` raises `NotImplementedError`.
- The model card honestly documents the scaffold's known failure modes: water-vapour cross-talk; dark-target retrieval noise; BRDF-induced apparent column density on slanted surfaces.
- The two sibling methane heads (`ogi_plume_unet`, `tdlas_plume_detector`) stay at their current stages per ADR-0008's first-adoption analysis.

### What changed since ADR-0009 was withdrawn

The 52nd audit-doc follow-up (2026-05-25) documented:

- Stanford Digital Repository PURL `qh001qt3946` is **ground-truth-only** — provides gas-flow CSVs, meteorological CSVs, sky-camera images, per-event metadata; does NOT redistribute the satellite scenes that the platform's hyperspectral head consumes.
- The 12 satellite instruments in the Stanford abstract refer to overpass coordination, not redistributed imagery.
- ADR-0009's Stage 1 plan was structurally infeasible (couldn't train without satellite scenes).
- ADR-0009 status updated Proposed → WITHDRAWN; ADR-0010 (architecture decision) explicitly preserved as dataset-agnostic.

The 53rd audit-doc follow-up (2026-05-25) documented:

- **Three-source license verification** of AVIRIS-NG candidates (the ADR-0008 framework's Candidate 3):
  - JPL-direct distribution (`avirisng.jpl.nasa.gov`) FAILS ADR-0008 §Criterion 3 — Caltech copyright + US Govt sponsorship; no explicit Creative Commons / public-domain grant.
  - NASA Earthdata default policy at `https://www.earthdata.nasa.gov/learn/use-data/data-use-policy`: verbatim **"Unless the content is marked with a use restriction or license, data provided from a NASA-led mission are licensed as Creative Commons Zero (CC0)"**.
  - NASA CMR catalog (collection `C2389764676-ORNL_CLOUD` / DOI `10.3334/ORNLDAAC/1727` / ShortName `CH4_Plume_AVIRIS-NG_1727`): UseConstraints.LicenseURL points only to NASA Earth Science Data and Information Policy; no per-dataset override; no AccessConstraints.
- **Verdict**: ORNL DAAC distribution of AVIRIS-NG California 2016-2017 is licensed CC0 by the NASA default → **PROVISIONALLY PASSES Criterion 3**.

### Why AVIRIS-NG California 2016-2017 specifically (vs other AVIRIS-NG distributions)

The AVIRIS-NG instrument has multiple distinct dataset distributions, each with its own governance:

| Distribution | Scope | License posture | Verdict |
|---|---|---|---|
| **ORNL DAAC California 2016-2017** | California point-source methane plumes (O&G, landfills, wastewater, dairy, mining); DOI 10.3334/ORNLDAAC/1727 | NASA Earth Science Data Policy → CC0 default per 53rd follow-up | **SELECTED for Stage 1** |
| JPL-direct IS-GEO 2017 Four Corners | 1 scene, methane detection benchmark | Caltech copyright + US Govt sponsorship; ambiguous | REJECT — license fails Criterion 3 |
| JPL-direct IS-GEO 2020 (10 scenes O&G / landfill / etc.) | 10 scenes, multi-application emission types | Same Caltech copyright wrapper as 2017 benchmark | REJECT — license fails Criterion 3 |

The ORNL DAAC distribution is the clean license posture; this ADR commits to that specific distribution only.

---

## Decision

**The platform adopts AVIRIS-NG California 2016-2017 (ORNL DAAC distribution; CC0 by NASA default) as the Stage 1 first-real-data corpus for the methane `hyperspectral_plume_detector` head, paired with NASA EMIT L2B V002 as the held-out-site validation corpus per ADR-0008 §Criterion 7.**

- **Selected training corpus** (verbatim citation from NASA CMR metadata, retrieved 2026-05-25):
  > Thorpe, A.K., B.D. Bue, D.R. Thompson, and R.M. Duren. 2019. *Methane Plumes Derived from AVIRIS-NG over Point Sources across California, 2016-2017*. ORNL DAAC, Oak Ridge, Tennessee, USA. `https://doi.org/10.3334/ORNLDAAC/1727`.
- **License**: Creative Commons Zero (CC0) — Public Domain Dedication. Governance via NASA Earth Science Data and Information Policy default applied to NASA-led mission data without a per-dataset override (verified 2026-05-25 via NASA CMR + Earthdata policy page; see 53rd follow-up).
- **Citation strictly required?**: CC0 has NO attribution requirement. The platform commits to citing Thorpe et al. (2019) as best practice + to acknowledge the data source in customer-facing deliverables, but the citation is **operationally voluntary** under CC0 (unlike CC-BY 4.0 which has §3(a)(1) attribution-required).
- **Selected held-out validation corpus**: NASA EMIT L2B Estimated Methane Plume Complexes V002. DOI `10.5067/EMIT/EMITL2BCH4PLM.002`. License: "openly shared, without restriction, in accordance with the EOSDIS Data Use and Citation Guidance" verbatim from compliance agent's 49th-follow-up verification. **Carry-over from ADR-0009 unchanged** — EMIT V002 was correctly selected as the held-out validation pair; only the training corpus changes.

**Promotion outcome (target)**: `MODEL_VERSION_REGISTRY["hyperspectral"]` bumps from `0.1.0-scaffold` (rule-based) to `0.2.0-candidate` (first neural model, real-data-trained on AVIRIS-NG California + held-out-validated on EMIT V002). **Stays at `-candidate`**, NOT `-shadow`, per the cv-ml hard rule — even with cross-instrument held-out validation, EMIT V002 is not a CUSTOMER site. `-shadow` advancement remains gated on per-tenant Candidate 6 operator LDAR validation OR a published held-out-customer-site benchmark.

### Why AVIRIS-NG California 2016-2017 + EMIT V002 (vs the rejected alternatives)

- **AVIRIS-NG California (training) over Stanford 2024-2025 (training)**: Stanford was WITHDRAWN — ground-truth-only, no satellite scenes. AVIRIS-NG California **DOES** ship hyperspectral imagery products derived from the airborne sensor (subject to adoption-time inspection of file format — see Negative Consequences). The Stanford-withdrawal lesson is incorporated into ADR-0011's Negative Consequences + Integration Plan Phase A.
- **AVIRIS-NG California over JPL-direct IS-GEO 2017/2020 benchmarks**: JPL-direct license fails Criterion 3; ORNL DAAC license passes. Same instrument family, different distribution channel = different verdicts.
- **EMIT V002 (held-out) carries over from ADR-0009**: cross-instrument (airborne AVIRIS-NG → satellite EMIT ISS) + cross-temporal-and-geographic (California 2016-2017 → global 2022+) generalisation test. Stronger held-out signal than ADR-0009's original Stanford-with-EMIT pair would have produced (Stanford was 2 controlled-release sites; AVIRIS-NG California is broader scope).
- **Single-corpus VS multi-corpus training**: defer multi-corpus training to a future iteration. AVIRIS-NG California alone is the cleanest Stage 1 path; expansion (e.g. + JPL-direct 2020 IS-GEO if license clears OR + MethaneMapper UCSB MHS if LICENSE file clears) is incremental, not blocking for Stage 1.

### Integration plan

The adoption workstream follows the ADR-0006 / ADR-0007 / (withdrawn ADR-0009) pattern, with **a hardened Phase A inspection gate up front** that incorporates the Stanford-withdrawal lesson:

1. **Phase A — Pre-download file-format inspection (HARDENED PER STANFORD LESSON)**:
   - Fetch the ORNL DAAC dataset's file manifest (the per-collection list of distributed files + per-file format / size — should be accessible via CMR granule search OR the DAAC's per-collection file-listing endpoint).
   - **VERIFY: the dataset ships per-pixel column-density tiles (the platform's `MethaneExtraction.modality = "hyperspectral"` input contract) AND per-pixel plume masks OR plume polygons.** If only plume bounding boxes / event-level metadata are shipped without spatial pixel-level annotations, this ADR is WITHDRAWN before any code is authored — same posture as ADR-0009.
   - **VERIFY: the sample scale meets ADR-0008 §Criterion 1 (≥ 100 scenes covering ≥ 3 emission scales)**. The dataset description says "methane plumes over point sources" but per-scene count + emission-rate distribution must be confirmed before adapter authoring.
   - **Document the Phase A inspection** in a sibling 54th+ audit-doc follow-up REGARDLESS of outcome (pass = adoption proceeds; fail = ADR-0011 withdrawn with finding).
2. **Operator IT lead** onboards ORNL DAAC as a Category 11-adjacent **Training-data source (NASA archive)** supplier per `compliance/frameworks/supplier_relationships.md` §4.1. ORNL DAAC is a NASA-funded Distributed Active Archive Center; CC0 license + NASA institutional posture satisfy §4.1 step 3 universal High-risk criteria. The supplier register row is created with `risk_level = "Low"` (NASA institutional source; permissive license; no per-record PII).
3. **Compliance agent** populates the `intellectual_property.md` §4.2 row: `License = CC0 (NASA Earth Science Data Policy default)`, `Authorisation Trail = CMR UMM metadata + NASA Earthdata policy verbatim quote (53rd follow-up)`, `Attribution = "Thorpe et al. (2019)" — OPERATIONALLY VOLUNTARY under CC0 but committed as best practice`.
4. **Operator** downloads the corpus to `_external/aviris_ng_california_2016_2017/` (gitignored per existing `_external/` rule).
5. **cv-ml agent** authors `scripts/adapt_aviris_ng_california_to_npz.py`:
   - Loads the corpus from `_external/aviris_ng_california_2016_2017/`.
   - Per scene: extracts retrieved column-density tile + co-registered plume mask (rasterised from polygon if needed) → 64×64 tiles per the ADR-0010 input contract.
   - Emits per-tile `.npz` at `ml/training/oil_gas/methane/data/aviris_ng_california_v1/{train,val}/` with: `column_density` (float32 64×64 ppm·m), `mask` (uint8 64×64 binary plume mask).
   - Writes `MANIFEST.json` with per-corpus provenance (DOI 10.3334/ORNLDAAC/1727, CMR collection C2389764676-ORNL_CLOUD, retrieval datetime, per-split tile counts, per-emission-scale-tier counts, **CC0 + voluntary citation string**).
6. **cv-ml agent** authors `scripts/train_methane_hyperspectral_aviris_ng_california.py`:
   - Implements BOTH architecture (a) per-pixel CNN AND architecture (c) learned-threshold baseline per ADR-0010 §Decision.
   - Promotion rule: per-pixel CNN must beat learned-threshold by ≥ 0.10 F1 + non-degenerate confusion matrix + ≥ 3 emission scales reachable.
   - Same `class_weights` + `checkpoint_every` + `mixed_precision` cfg pattern as `scripts/train_methane_ogi_synthetic.py`.
7. **Registry bump**: `ml/inference/oil_gas/methane/_version.py` updates `("hyperspectral_plume_detector", "0.1.0", "scaffold")` → `("hyperspectral_plume_detector", "0.2.0", "candidate")`. `HyperspectralPlumeDetector` class body REPLACED with the per-pixel CNN architecture from ADR-0010; `from_pretrained()` contract changes from raising `NotImplementedError` to loading weights.
8. **Held-out evaluation against EMIT V002**: separate evaluation pass after promotion. Tests cross-instrument generalisation (airborne AVIRIS-NG → satellite EMIT).
9. **Audit-doc follow-ups**: 54th = Phase A inspection outcome (pass-or-fail); 55th = adoption-workstream completion (if Phase A passes); also model card update + IP framework §4.2 row + supplier-relationships ORNL DAAC row.

---

## Consequences

### Positive

- **Methane domain unblocked.** ADR-0009 withdrawal left the methane hyperspectral path stalled; ADR-0011 re-opens it with a cleanly-verified-license corpus. Same Stage-1-pattern shape, different dataset.
- **License posture cleanest possible.** CC0 is even more permissive than the CC-BY 4.0 of Stanford / GWHD or the Apache-2.0 of HuggingFace AndrzejDD — no attribution requirement, no commercial restriction, no share-alike. Reduces compliance overhead.
- **Hardened Phase A gate.** The Stanford-withdrawal lesson is incorporated as the FIRST step of the integration plan, BEFORE any operator IT lead onboarding or adapter authoring. Cost of a future withdrawal (if Phase A fails) is ~1 hour of file-manifest inspection, not 6+ hours of bulk download + adapter debugging.
- **Architecture commitments survive.** ADR-0010 is dataset-agnostic by design; its per-pixel CNN + learned-threshold baseline + Transformer rejection all carry over unchanged. Reuse of ADR-0010 is the value of its dataset-agnostic framing.
- **Held-out evaluation pair stronger than Stanford+EMIT would have been.** AVIRIS-NG California (broad point-source scope) → EMIT (global operational scope) is a more diverse cross-instrument + cross-geographic test than Stanford controlled-release would have provided.
- **Three platform domains now have Stage 1 selections committed (when this ADR's Phase A passes).** Solar via ADR-0001 IRSAD; agriculture via ADR-0006 GWHD; substation via ADR-0007 HF AndrzejDD; methane via ADR-0011 AVIRIS-NG. Brings the "first head per domain" milestone from 3/4 to 4/4 — if Phase A passes.

### Negative

- **Phase A may still find structural issues.** ORNL DAAC's CMR metadata doesn't expose per-file format — the inspection is a real check, not a formality. The dataset MIGHT ship plume polygon annotations without per-pixel masks, OR scene metadata without retrieved column-density products. If so, ADR-0011 is honest-withdrawn (same pattern as ADR-0009).
- **California-only training geographic scope.** AVIRIS-NG California 2016-2017 is single-state scope; the trained head's generalisation to non-California emission sources (Permian Basin, Marcellus, North Slope, international) is tested by EMIT V002's global scope BUT may be limited by the training distribution's California bias. Honest-scope: California training → global validation is a domain-shift test; the head's `-shadow` advancement still requires per-tenant Candidate 6 validation regardless.
- **Sample scale TBD until Phase A.** ADR-0008 §Candidate 3 said "2020 dataset: 10 scenes" but that's the JPL-direct IS-GEO 2020 collection (REJECTED for license). The ORNL DAAC California 2016-2017 sample scale is not exposed by CMR top-level metadata; per-granule listing is required.
- **Multi-day adoption workstream, NOT same-day.** Same posture as the withdrawn ADR-0009 — architecture decision (already done via ADR-0010) + Phase A inspection + adapter authoring + trainer authoring + training + held-out evaluation + documentation is 2-5 days realistically.
- **Two sibling methane heads remain at scaffold.** `ogi_plume_unet` adoption blocked on GasVid author-contact OR per-tenant Candidate 6. `tdlas_plume_detector` structurally blocked.
- **Stays at `-candidate`, NOT `-shadow`.** Even with the cross-instrument held-out validation pair (AVIRIS-NG → EMIT), the held-out corpus is NOT a customer site.

### Out of scope (for this ADR; explicit follow-ups)

- **Phase A inspection of ORNL DAAC file manifest** — first step of the adoption workstream; the gating check that determines whether ADR-0011 proceeds or withdraws.
- **Trainer + adapter implementation** — adoption-workstream concern; architecture is already committed in ADR-0010.
- **Per-instrument input normalisation** — flagged as the adoption-workstream's first major debugging task in ADR-0010; carries over.
- **Hyperparameter tuning** (learning rate, batch size, epochs, focal-Tversky α/β) — adoption-workstream.
- **EMIT V002 cross-instrument generalisation eval methodology** — adoption-workstream.
- **`-shadow` advancement** — gated on per-tenant Candidate 6 OR a published held-out-customer-site benchmark.
- **`ogi_plume_unet` adoption** — blocked on GasVid author-contact OR per-tenant Candidate 6.
- **`tdlas_plume_detector` advancement** — structurally blocked; per-tenant only.
- **Multi-corpus training expansion** — JPL-direct 2020 IS-GEO (if license clears via separate procedural agreement) OR MethaneMapper UCSB MHS (if LICENSE file clears) MAY be added as supplementary training in a future iteration. Not blocking for Stage 1.

---

## Alternatives considered

### Alternative A — Stay with Stanford 2024-2025 + obtain satellite scenes externally (the two-corpus join pattern)

Rejected for Stage 1. Two-corpus join (Stanford ground truth + EMIT/AVIRIS-NG/etc. scenes joined via overpass timestamp + lat/lon proximity) is technically feasible BUT is a materially larger workstream:
- The satellite-scene corpus must also pass selection-criterion verification.
- The join logic (temporal alignment, geo-coordinate matching, scene cropping) is non-trivial adapter code.
- Stanford's value-add (controlled-release ground truth) is preserved BUT at the cost of orchestrating two corpora simultaneously.

Tagged for a future Stage 2+ iteration. The Stage 1 priority is "land a working Stage 1 selection ASAP" — single-corpus AVIRIS-NG California is the simpler path.

### Alternative B — Adopt JPL-direct IS-GEO 2020 (10 scenes O&G/landfill/etc.) instead of ORNL DAAC California 2016-2017

Rejected on license incompatibility per the 53rd follow-up. JPL-direct distribution carries the Caltech copyright wrapper; no explicit Creative Commons / public-domain grant. ORNL DAAC distribution is the clean license posture.

### Alternative C — Adopt EMIT V002 as primary training corpus (skip the airborne stage)

Rejected. EMIT V002 plume complexes ground truth IS the EMIT retrieval algorithm itself (algorithmic-derived per-pixel ppm·m); training on it teaches the head to reproduce the retrieval, not to detect physical plumes. AVIRIS-NG California has Thorpe et al. (2019) expert-reviewed plume products with multi-stage verification — stronger supervised-learning signal. EMIT is the right held-out test, not the right training data.

### Alternative D — Defer methane Stage 1 entirely; prioritise per-tenant Candidate 6 onboarding

Considered, rejected. Per-tenant Candidate 6 (operator-collected LDAR records) has indefinite timeline (depends on midstream/utility tenant onboarding). Adopting AVIRIS-NG California NOW does NOT preclude future Candidate 6 adoption — the trained `0.2.0-candidate` is the public-corpus checkpoint; a future `0.3.0-candidate` (or per-tenant variant) lands when Candidate 6 data arrives. Sequencing: public Stage 1 first; per-tenant when available.

### Alternative E — Wait for MethaneMapper UCSB MHS LICENSE file verification before any Stage 1 selection

Rejected. MethaneMapper has the largest single hyperspectral methane corpus (1,200+ AVIRIS-NG flight lines per ADR-0008 §Candidate 4) but requires manual LICENSE-file inspection by operator IT lead. Adopting AVIRIS-NG California NOW does NOT preclude future MethaneMapper expansion — both could be combined as Stage 2+ multi-corpus training if MethaneMapper's LICENSE clears. Don't block on the slower path.

---

## Verification

- **Training corpus license verified (2026-05-25)**: three-source pass per the 53rd audit-doc follow-up:
  1. JPL PDF extraction confirmed Caltech-copyright posture (the FAILING path the ADR explicitly rejects).
  2. NASA Earthdata default policy verbatim: "Unless the content is marked with a use restriction or license, data provided from a NASA-led mission are licensed as Creative Commons Zero (CC0)" — at `https://www.earthdata.nasa.gov/learn/use-data/data-use-policy`.
  3. NASA CMR catalog metadata for collection `C2389764676-ORNL_CLOUD`: UseConstraints.LicenseURL points only to NASA Earth Science Data Policy; no per-dataset override.
- **Training corpus DOI**: `10.3334/ORNLDAAC/1727`.
- **Training corpus citation (verbatim from NASA CMR UMM metadata 2026-05-25)**: "Thorpe, A.K., B.D. Bue, D.R. Thompson, and R.M. Duren. 2019. Methane Plumes Derived from AVIRIS-NG over Point Sources across California, 2016-2017. ORNL DAAC, Oak Ridge, Tennessee, USA. https://doi.org/10.3334/ORNLDAAC/1727".
- **Held-out validation corpus license verified (2026-05-25 via 49th follow-up + carry-over from ADR-0009)**: NASA EMIT L2B V002 — "openly shared, without restriction, in accordance with the EOSDIS Data Use and Citation Guidance" verbatim. V001 decommissioned 2026-03-26; V002 only.
- **Held-out validation corpus DOI**: `10.5067/EMIT/EMITL2BCH4PLM.002`.
- **License snapshot age**: 2026-05-25. Re-verification required at adoption per Selection Criterion 3 (ADR-0007 §192 precedent).

### Cross-references to ADR-0008 selection criteria

- **Criterion 1 hyperspectral (≥ 100 scenes × ≥ 3 emission scales)**: **TBD AT PHASE A INSPECTION**. ORNL DAAC CMR metadata doesn't expose per-collection file count; per-granule listing required. If Phase A finds sample scale below threshold, ADR-0011 is withdrawn with finding.
- **Criterion 2 annotation completeness**: **TBD AT PHASE A INSPECTION**. Per-pixel column density + per-pixel plume masks (or rasterisable polygons) required.
- **Criterion 3 license compatibility**: **SATISFIED** — CC0 default per the 53rd follow-up.
- **Criterion 4 regulatory pathway**: SATISFIED — NASA-distributed publicly via ORNL DAAC; no EPA OOOOa/OOOOb evidence-of-record overlay; no NERC CIP / CEII overlay (methane, not substation).
- **Criterion 5 SOC 2 / ISO 27001 for commercial vendors**: NOT APPLICABLE — ORNL DAAC is a NASA-funded archive (institutional), not a commercial vendor. Same exemption as Stanford Digital Repository (ADR-0009) and Zenodo (GWHD ADR-0006).
- **Criterion 6 cost cap (≤ USD 25,000)**: SATISFIED — free (publicly distributed NASA data).
- **Criterion 7 held-out-site validation**: SATISFIED via the **multi-corpus split pattern**: train on AVIRIS-NG California 2016-2017 (airborne, California point sources); validate on EMIT V002 (satellite, global operational scenes). Different instruments + different geographic + different temporal coverage.
- **Criterion 8 NDAA / supplier-relationships §3.1 alignment**: NOT APPLICABLE — AVIRIS-NG is airborne NASA sensor; EMIT is ISS satellite. No drone-hardware traceability surface to NDAA-validate.

### Integration plan trace

- **Step 1 (NEW vs ADR-0009 — the hardened Phase A gate)**: file-format inspection BEFORE operator IT lead onboarding. Withdraws this ADR if dataset doesn't ship per-pixel column-density + plume masks.
- **Step 2**: operator IT lead onboards ORNL DAAC per supplier-relationships §4.1.
- **Step 3**: download AVIRIS-NG California to `_external/aviris_ng_california_2016_2017/`.
- **Step 4**: architecture is already committed in ADR-0010 (no decision needed).
- **Step 5**: `scripts/adapt_aviris_ng_california_to_npz.py` adapter authoring.
- **Step 6**: `scripts/train_methane_hyperspectral_aviris_ng_california.py` trainer authoring (BOTH architectures per ADR-0010).
- **Step 7**: training + promotion via the comparison-matrix rule from ADR-0010.
- **Step 8**: held-out evaluation against EMIT V002.
- **Step 9**: operator IT lead approves + emits `change.merged` with `change_category = "model_version"`.

---

## Cross-references

- **Predecessor ADR**: `docs/adr/ADR-0009-methane-hyperspectral-first-real-data-adoption.md` (WITHDRAWN 2026-05-25). ADR-0011 supersedes ADR-0009.
- **Architecture decision (carries over)**: `docs/adr/ADR-0010-methane-hyperspectral-first-neural-architecture.md` (Proposed; dataset-agnostic by design; survives the ADR-0009 → ADR-0011 dataset swap).
- **Framework ADR**: `docs/adr/ADR-0008-methane-real-data-adoption.md` (ADR-0011 lands the Stage 1 selection ADR-0008 deferred for the hyperspectral head — second attempt after ADR-0009's withdrawal).
- **Agriculture precedent**: `docs/adr/ADR-0006-gwhd-adoption.md` (CC-BY 4.0 Stage 1 pattern; similar academic-institutional-source posture).
- **Substation precedent**: `docs/adr/ADR-0007-substation-component-classifier-first-real-data-adoption.md` (demonstrated end-to-end same-day adoption shape; methane is materially larger because architecture is from-scratch — confirmed by ADR-0010).
- **Audit-doc follow-ups providing context**: 49th (ADR-0008 framework drafting), 50th (ADR-0009 drafting), 51st (ADR-0010 architecture decision), 52nd (ADR-0009 WITHDRAWN with finding), 53rd (AVIRIS-NG license re-verification), upcoming 54th (this ADR's drafting workstream).
- **Model card**: `ml/cards/oil_gas/methane/hyperspectral_plume_detector.md` — to be updated by the adoption workstream with the Stage 1 adoption sub-section (per the ADR-0007 model-card precedent).
- **Inference head**: `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py` (rule-based body to be replaced with the per-pixel CNN from ADR-0010 + ADR-0011's training run output).
- **Existing OGI trainer**: `scripts/train_methane_ogi_synthetic.py` (template for the hyperspectral trainer authoring; same focal-Tversky loss + cfg patterns).
- **Adapter**: NEW — `scripts/adapt_aviris_ng_california_to_npz.py` to be authored.
- **Trainer**: NEW — `scripts/train_methane_hyperspectral_aviris_ng_california.py` to be authored.
- **IP framework**: `compliance/frameworks/intellectual_property.md` §4.2 (training-data IP row to be populated at adoption workstream completion; CC0 license posture is novel — first CC0 row in the §4.2 inventory if adoption succeeds).
- **Supplier-relationships framework**: `compliance/frameworks/supplier_relationships.md` §4.1 (ORNL DAAC supplier-register row to be created at operator IT lead onboarding).
