# ADR-0008: Methane real-data adoption — candidate framework

- **Status**: Proposed
- **Date**: 2026-05-25
- **Domain**: Oil & gas (methane) — three inference heads:
  - `ml/inference/oil_gas/methane/models/ogi_plume_unet.py` + `ml/training/oil_gas/methane/ogi_train.py` + `ml/cards/oil_gas/methane/ogi_plume_unet.md`
  - `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py` + `ml/cards/oil_gas/methane/hyperspectral_plume_detector.md`
  - `ml/inference/oil_gas/methane/models/tdlas_plume_detector.py` + `ml/cards/oil_gas/methane/tdlas_plume_detector.md`
- **Decision-makers**: Platform owner; cv-ml agent (training pipeline); thermography agent (OGI calibration anchor); compliance agent (training-data IP, EPA OOOOa/OOOOb evidence-of-record, PHMSA pipeline-safety flow-through, supplier-relationships §4.1 onboarding); operator IT lead (per-deployment); per-tenant counsel (where utility/midstream-tenant data is the candidate source).

## Honest scope statement — read first

This ADR is a **decision framework**, not a decision. It enumerates the candidate datasets the platform has identified as plausible first-adoption paths for advancing the three methane heads past the synthetic-only stage that ADR-0001-style synthetic generators currently impose, plus the selection criteria the platform owner / operator IT lead / per-tenant counsel will apply when access lands.

**This ADR does NOT make the selection.** The selection requires:

1. **Operator IT lead** onboarding the vendor / source per `compliance/frameworks/supplier_relationships.md` §4.1 — including, for any High-risk supplier, SOC 2 Type II OR ISO/IEC 27001 attestation per §4.1 step 3 universal criteria.
2. **Platform owner** sign-off on cost and integration roadmap.
3. **Per-tenant counsel** review (where the candidate is operator-collected LDAR imagery — see Candidate 6 below; EPA OOOOa/OOOOb evidence-of-record implications are per-tenant, not per-platform).
4. **Compliance agent** sign-off that the License + Authorisation Trail row in `compliance/frameworks/intellectual_property.md` §4.2 can be populated truthfully.

The synthetic-data fallbacks (current `ogi_plume_unet-0.1.0-candidate` trained against `scripts/generate_methane_ogi_synthetic_dataset.py`; `hyperspectral_plume_detector-0.1.0-scaffold` and `tdlas_plume_detector-0.1.0-scaffold` rule-based bodies) continue to be the default training source until real-data adoption lands. All three heads stay at their current stage with the model card's "Honest scope" caveats unchanged.

The dataset roster + license terms below reflect **a 2026-05-25 snapshot of publicly known information** obtained via parallel `compliance` + `cv-ml` agent research passes. Distribution channels migrate; per-deployment counsel review is required before adoption, and the operator IT lead must re-verify each candidate's license + access procedure at the moment of adoption (not at the moment of ADR drafting). ADR-0007's re-verification discipline applies: licenses checked on 2026-05-23 had drifted by 2026-05-25 for several substation candidates.

**Sibling-ADR pattern**: this framework mirrors the structure of ADR-0004 (substation real-data adoption framework) and ADR-0005 (agriculture real-data adoption framework). Stage 1 selection per head — when access lands — is a separate follow-up ADR (the methane analogues of ADR-0006/GWHD and ADR-0007/HuggingFace AndrzejDD).

## Context

### Current state per head

| Head | Stage | Architecture | Synthetic trainer | Gap to advance |
|---|---|---|---|---|
| `ogi_plume_unet` | `0.1.0-candidate` | 4-stage U-Net + TemporalAttention bottleneck (`nn.Module`) | `scripts/train_methane_ogi_synthetic.py` against 1000 train + 200 val tiles (focal-Tversky loss); synthetic-val F1 ≈ 0.976 (overfit to synthetic clutter-free single-leak distribution) | Real controlled-release OGI clips with per-frame plume masks; multi-frame stacks to exercise the currently-untrained temporal-attention block (`T=1` shortcut in the synthetic trainer) |
| `hyperspectral_plume_detector` | `0.1.0-scaffold` | Robust z-score thresholding on column-density map (`median + MAD`); rule-based, NO learned parameters | None (rule-based) | Per-pixel column-density tiles (ppm·m) with co-registered plume masks; first neural model would learn methane-vs-water-vapour discrimination |
| `tdlas_plume_detector` | `0.1.0-scaffold` | DBSCAN clustering on `(x_m, y_m, log10(ppm_m))` after UTM reprojection; rule-based | None (rule-based) | Time-stamped, geolocated ppm-m point series labelled with cluster-level ground truth — for both hyperparameter calibration AND confidence-proxy calibration |

The cv-ml hard rule is unambiguous: **"Never deploy a model without a held-out test set from a *different* site than training data."** Each head's current stage is the rule's operational expression — the synthetic / rule-based ceilings are exactly where the rule expects them to be.

### Why methane real-data adoption is uniquely constrained vs substation + agriculture

Methane is structurally DIFFERENT from substation in two important ways:

1. **No NERC CIP-011 BCSI / CIP-004-7 / 18 CFR § 388.113 CEII overlay.** Substation imagery is regulator-restricted at the federal level because of the BES-Cyber-System-Information classification; methane data is NOT (per `compliance/jurisdictions/us_federal.md` "Critical infrastructure" sections). The federal-regulatory layer that constrains substation Candidate 3 (per-tenant utility O&M) does not apply to methane Candidate 6 (per-tenant operator LDAR records).
2. **A different evidence-of-record regime applies.** EPA OOOOa / OOOOb (40 CFR Part 60 Subparts; 60.5371b et seq.) governs LDAR survey recordkeeping for new oil & gas sources; PHMSA 49 CFR 192 governs natural-gas pipeline leak detection. These are evidence-of-record regimes, NOT data-classification regimes — meaning operator-collected LDAR imagery + records can be used by the operator and shared with the platform under standard DPA terms, but the platform's derived model becomes part of the operator's EPA / PHMSA / state regulator-facing evidence chain.

Methane is structurally DIFFERENT from agriculture in three important ways:

1. **No CIPSEA per-farm confidentiality criminal-penalty surface.** Agriculture has 7 U.S.C. § 2276 + USDA NASS handling per the agriculture model card. Methane LDAR data has commercial-sensitivity (leak frequency correlates with operational issues + repair history) but no federal criminal-penalty regime analogous to CIPSEA.
2. **Three modalities, three datasets needed.** Agriculture's GWHD adoption advanced ONE head (`plant_count`). Substation's HuggingFace AndrzejDD adoption advanced ONE head (`component_classifier`). Methane's three heads consume entirely different sensor modalities (OGI thermal IR, hyperspectral, TDLAS point-sensor) and CANNOT share a single first-adoption corpus — three separate Stage 1 selections may be required (one per modality), or two heads stay at synthetic / rule-based scaffold while one advances.
3. **Public OGI corpus license posture is materially WORSE than agriculture's.** Agriculture had GWHD CC-BY 4.0 (the cleanest license posture in the ADR-0005 candidate roster). Methane's OGI public corpus surface as of 2026-05-25 is: zero publicly-distributed datasets with explicit licenses on host page (the `awesome-ogi` roster of 5 academic OGI datasets has zero explicit-license rows; GasVid Stanford requires author-contact; EPA OGI Performance Study license unverified). Hyperspectral methane is the inverse — multiple CC-BY 4.0 / EOSDIS-open candidates.

### What "advancing past the current stage" requires per head

Per each head's "Pending — production data plan" model-card section:

- **`ogi_plume_unet` → `0.2.0-candidate` real-data-trained**: per-frame binary plume masks matching the existing `OgiPlumeDataset` `{image, mask}` contract; multi-frame stacks (T > 1) to exercise the temporal-attention block; held-out-site validation per cv-ml hard rule. The existing trainer composes unchanged when the adapter emits the same `.npz` per-tile schema.
- **`hyperspectral_plume_detector` → first neural model**: per-pixel column-density tiles (ppm·m or mol/m²) with co-registered plume masks; per-event mass-flux ground truth (kg/h) as bonus for the future quantification head. **This is a bigger architectural lift than OGI** — the head goes from rule-based to neural.
- **`tdlas_plume_detector` → hyperparameter grounding + optional first neural model**: time-stamped, geolocated ppm·m point series labelled with cluster-level ground truth (which N points belong to release event X at known rate Y kg/h). The rule-based DBSCAN scaffold doesn't strictly require training data — what it needs is hyperparameter grounding (eps, min_samples, confidence-proxy calibration). A learned model is **optional** and competes against the existing classical baseline.

---

## Decision

**TO BE MADE — this ADR documents the candidate options and selection criteria. The selection itself awaits operator IT lead onboarding, platform owner cost approval, per-tenant counsel review (where operator-sourced), and compliance sign-off on the License + Authorisation Trail row in `compliance/frameworks/intellectual_property.md` §4.2.**

The framework below enumerates seven candidate datasets the platform has identified across the three modalities, the selection criteria the platform owner / operator IT lead will apply, and the integration plan that ships if a candidate is selected. The expected workflow is: **one Stage 1 selection per head** (per-modality datasets are head-scoped); the platform-template `-shadow` checkpoint per head requires a held-out-site validation pass which may pull from a **different** dataset than the training corpus.

### Candidate dataset roster

The candidates below were identified via WebSearch + WebFetch on 2026-05-25 (parallel `compliance` agent research pass). URLs + license posture are honest snapshots; per-deployment re-verification is mandatory.

| # | Source | Modality | License (snapshot 2026-05-25) | Access mechanism | Scope | Verdict |
|---|---|---|---|---|---|---|
| 1 | **Stanford 2024-2025 Large-Scale Controlled Methane Releases** | Hyperspectral satellite (12 instruments) | **CC-BY 4.0** verified verbatim on Stanford Digital Repository landing page (`https://purl.stanford.edu/qh001qt3946`) | Open download | Hundreds of controlled methane releases co-registered with overpasses from 12 hyperspectral methane satellites; supporting meteorological + gas-flow data | **ADOPTABLE as Stage 1 for `hyperspectral_plume_detector`** — direct analogue of GWHD/ADR-0006 + AndrzejDD/ADR-0007 |
| 2 | **NASA EMIT L2B Estimated Methane Plume Complexes V002** | Hyperspectral satellite (ISS imaging spectrometer) | **"openly shared, without restriction, in accordance with the EOSDIS Data Use and Citation Guidance"** verified verbatim | Open download via NASA EarthData (DOI `10.5067/EMIT/EMITL2BCH4PLM.002`); V001 decommissioned 2026-03-26 — use V002 only | Global coverage 54°N to 54°S; methane plume complexes at 60 m resolution with ppm·m + uncertainty | **ADOPTABLE as Stage 1** OR as held-out-validation pair for Candidate 1 |
| 3 | **NASA AVIRIS-NG 2017 + 2020 Benchmark Methane Datasets (IS-GEO)** | Hyperspectral airborne | Caltech / JPL distribution; license string not verbatim-verifiable on landing page (page rendering thin); per NASA standard, typically permissive-with-attribution; **per-deployment counsel review required** | JPL hosted (`https://avirisng.jpl.nasa.gov/benchmark_methane_data.html`) | 2017: 1 scene (Four Corners). 2020: 10 scenes (O&G / landfill / wastewater / mining / agriculture) + 4 CO2 power plant plumes | **DEFER — license verbatim verification required** at adoption per cv-ml hard rule on documented license |
| 4 | **MethaneMapper MHS dataset (UCSB)** | Hyperspectral airborne | **"UCSB license"** referenced from README; LICENSE file contents not verified verbatim | GitHub (`https://github.com/UCSB-VRL/MethaneMapper-Spectral-Absorption-aware-Hyperspectral-Transformer-for-Methane-Detection`) | 1,200+ AVIRIS-NG flight lines 2015-2022 per arXiv 2304.02767 — **largest single hyperspectral methane corpus identified** | **DEFER — LICENSE file inspection required**; if permissive, superior in scale to Candidates 1+2 |
| 5 | **Carbon Mapper Data Portal** | Hyperspectral satellite | **Modified CC BY-SA non-commercial-by-default** — incompatible with commercial-platform posture; **commercial use requires separate Terms of Use review + Carbon Mapper contact** | Open data portal (`https://carbonmapper.org/data`) | Global methane + CO2 super-emitter plume observations | **REJECT for commercial deployment** without separate Carbon Mapper agreement. Analogous to ADR-0005 Agriculture-Vision research-only-by-default rejection. |
| 6 | **Per-tenant operator-collected LDAR imagery + records** | OGI + (operator-scope) hyperspectral / TDLAS | **Per-tenant proprietary**; flows through per-tenant DPA addendum; operator authorises specific training-data use per DPA §4 | Per-tenant DPA §10 (cloud sub-services) + §11 (DLP egress) + per-tenant amendment authorising training-data use | Per-tenant scope. Rough order-of-magnitude estimate: a mid-sized US midstream operator with 100 compressor stations × 2 OGI inspections/yr × 3 yrs × ~30 components/station = **~18,000 OGI clips + per-component leak/no-leak labels** | **Most-realistic OPERATIONAL path** — analogue of ADR-0004 substation Candidate 3 + ADR-0005 agriculture Candidate 6. Trained model is per-tenant, not cross-tenant. |
| 7 | **GasVid (Stanford / Wang et al. 2019)** | OGI thermal IR (FLIR GF320) | **No license published on landing page**; per-paper data-release link required; Stanford authors | arXiv 1904.08500 + downstream VideoGasNet ScienceDirect 2022 | 31 videos × 24 min ≈ 669,600 frames at METEC 2017-07-10/14; per-leak-size labels (5.3-2051.6 g/h) | **DEFER pending author-contact license verification**. Most realistic OGI public-corpus candidate IF license clarifies. **Honest negative**: per cv-ml hard rule on documented license, currently not adoptable. |
| 8 | **Continued synthetic-data augmentation** | Synthetic OGI / hyperspectral / TDLAS | **Platform-owner copyright** | In-repo generator extensions of `scripts/generate_methane_ogi_synthetic_dataset.py` + new generators for hyperspectral and TDLAS modalities | Scales arbitrarily — generator-bounded. Multi-frame plume dispersion physics; CFD plume rendering; sensor NUC drift; humid-condition water-vapor cross-talk for hyperspectral; specular-return false positives for TDLAS | **Documented FALLBACK only** — heads stay at current stage regardless of synthetic scale per cv-ml hard rule |

### Rejected / unenumerated candidates

The following candidates surfaced during the 2026-05-25 research pass but are NOT included in the roster above:

- **awesome-ogi roster** (Gas-DB, GOD-Video, SimGas, IGS, CGD per `https://github.com/ProAlize/awesome-ogi`) — five academic OGI datasets, **zero with explicit licenses on landing pages**. Per cv-ml hard rule, none adoptable.
- **EPA OGI Performance Study Dataset** (`https://catalog.data.gov/dataset/ogi-perfromance-study-dataset`) — likely U.S. Government public domain under 17 U.S.C. § 105 but license-page link unreachable on 2026-05-25; label format is operator-detection-outcome (operator saw/missed leak), NOT per-pixel plume mask. Could serve as **held-out evaluation reference** but not Stage 1 training.
- **FLIR Conservator subscription** — vendor commercial license + MSA; methane / OGI subset must be verified directly with FLIR sales. Same posture as ADR-0004 Candidate 5.
- **GHGSat satellite methane via NASA CSDA program** — non-commercial-by-default (NASA CSDA EULA); commercial requires direct GHGSat licensing.
- **Copernicus Sentinel-5P TROPOMI Methane L2** — Copernicus open data permissive in principle; coarse resolution (~7 km × 5.5 km pixel) makes per-pixel segmentation information-poor at TROPOMI scale.
- **EDF MethaneAIR L4 via Google Earth Engine** — Earth Engine catalog license needs verbatim verification; EDF distribution posture varies.
- **Stanford/EDF Mobile Monitoring Challenge** — aggregate published results only; raw per-team data per-confidential.
- **TDLAS academic / vendor archives** (Picarro, ABB Los Gatos, etc.) — no public corpus with redistribution rights identified.

### Selection criteria

A candidate dataset must satisfy **all** of the following to be selected. **The thresholds below are HEAD-SPECIFIC and re-derived for methane** — the substation §140-153 numbers do not transfer mechanically because the per-head label units differ.

| # | Criterion | Threshold (per head) | Owner |
|---|---|---|---|
| 1 | **Minimum sample size** | OGI: ≥ 1,000 labelled frames covering ≥ 3 leak-rate decades (≤1, 1-10, ≥10 g/h equivalent). Hyperspectral: ≥ 100 scenes with co-registered plume masks covering ≥ 3 emission scales (super-emitter ≥1000 kg/h, mid-tier 10-1000 kg/h, sub-tier ≤10 kg/h). TDLAS: ≥ 5 release events with ≥ 50 ppm·m points per event for cluster-formation hyperparameter calibration. | cv-ml |
| 2 | **Annotation completeness** | OGI: per-frame binary plume mask matching `OgiPlumeDataset.{image, mask}` contract; multi-frame stacks preferred (T>1 to exercise temporal attention). Hyperspectral: per-pixel column-density (ppm·m) + co-registered binary plume mask + per-event mass-flux (kg/h, optional but valuable). TDLAS: time-stamped geolocated ppm·m points + per-cluster ground-truth release-rate. | cv-ml + thermography |
| 3 | **License compatibility** | License explicit on publication-host landing page or vendor agreement; permissive enough for the platform's BSD-permissive code license (CC-BY 4.0, MIT, Apache 2.0, U.S. public domain, NASA EOSDIS open all qualify; LGPL-flavoured data licenses acceptable per the existing `simplekml` precedent in `compliance/frameworks/intellectual_property.md` §3.3; research-only-by-default OR non-commercial OR vendor-MSA-only licenses are NOT compatible with commercial deployment without a separate agreement). **The 2026-05-25 substation re-verification finding (ADR-0007) demonstrates that 2-day-old license snapshots can drift — re-verification at adoption is mandatory.** | compliance |
| 4 | **Regulatory pathway documented** | Per-deployment: either (a) the dataset is publicly distributed + anonymised (Candidates 1, 2, 3, 4, 7); OR (b) per-tenant DPA addendum executes (Candidate 6) with explicit training-data authorisation language + EPA OOOOa/OOOOb evidence-of-record flow-through + per-tenant destruction-certificate language. **No NERC CIP-011 / CEII overlay applies (unlike substation Candidate 3).** | compliance + per-tenant counsel |
| 5 | **Vendor SOC 2 / ISO 27001 attestation** (where applicable) | For commercial vendors only (HuggingFace Inc. if a HuggingFace-hosted corpus is selected; FLIR Conservator subscription): SOC 2 Type II OR ISO/IEC 27001 (2013 or 2022) attestation within 12 months of issuance per `compliance/frameworks/supplier_relationships.md` §4.1 step 3. Standards-body + NASA + academic + public-domain candidates exempt. | operator IT lead |
| 6 | **Cost cap** | First-year adoption cost ≤ **USD 25,000** as a rough order of magnitude for methane (lower than substation USD 50,000 because methane public corpora are dominated by NASA / academic free-distribution paths; operator IT lead approves above this floor; platform owner approves above USD 100,000) | platform owner + operator IT lead |
| 7 | **Held-out-site validation set** | The training corpus AND a held-out validation corpus from a **different** site / campaign / publication — per the cv-ml hard rule. Validation set may come from a different Candidate than training (e.g., train on Candidate 1 Stanford controlled releases, validate on Candidate 2 EMIT operational scenes; OR train on Candidate 7 GasVid METEC, validate on EPA OGI Performance Study as the held-out controlled-release reference). **Honest framing**: METEC-only or single-facility controlled-release corpora may NOT naturally satisfy the cv-ml hard rule — a multi-corpus training + validation split is the expected resolution. | cv-ml |
| 8 | **NDAA / supplier-relationships §3.1 alignment** (where applicable) | For collection-equipment-traceable datasets (Candidate 6 operator LDAR): the operator IT lead confirms the collection-drone vendor + OGI-camera vendor postures are acceptable under the per-tenant ASDA / FAR 52.240-1 / NDAA Section 1709 determination. NASA + academic candidates exempt (no upstream drone-hardware traceability for satellite/airborne corpora). | operator IT lead |

### First-adoption analysis — which head + candidate is the most realistic first path

**Most realistic Stage 1 path TODAY: `hyperspectral_plume_detector` via Candidate 1 (Stanford 2024-2025 Controlled Releases, CC-BY 4.0).**

Reasoning:

- **License**: Stanford Stanford Digital Repository CC-BY 4.0 verbatim-verified on 2026-05-25. Direct analogue of GWHD (ADR-0006) and HuggingFace AndrzejDD (ADR-0007).
- **Scale + annotation**: hundreds of controlled releases co-registered with 12 satellite instruments + meteorological data + gas-flow ground truth. Meets Criterion 1 + Criterion 2 for the hyperspectral head.
- **Held-out validation**: pairs naturally with Candidate 2 (NASA EMIT V002) for held-out-instrument-and-site validation per Criterion 7.
- **Cost**: free (publicly distributed).
- **Architectural lift**: the head goes from rule-based to a first neural model. This is a non-trivial cv-ml workstream — bigger than the substation `component_classifier` advancement that simply re-trained an existing CNN against a new corpus.
- **Honest caveat**: hyperspectral is satellite/airborne scope, NOT drone OGI scope. A `hyperspectral_plume_detector-0.2.0-candidate` advancement does NOT advance `ogi_plume_unet` (which is the head most operationally tied to the platform's drone-inspection deliverable).

**Second-most realistic: `ogi_plume_unet` via Candidate 7 (GasVid Stanford) — DEFER pending author-contact license verification.**

Reasoning:

- **Architectural readiness**: `ogi_plume_unet` is the only head with an existing trained checkpoint + working trainer + working data contract (`OgiPlumeDataset.{image, mask}`). The Stage 1 advancement shape is identical to GWHD → `plant_counter-0.2.0-candidate` and AndrzejDD → `component_classifier-0.2.0-candidate`.
- **Scale**: GasVid is ~669,600 OGI frames with per-leak-size labels — far in excess of Criterion 1's threshold for OGI.
- **Honest blocker**: license string not on landing page. **Per cv-ml hard rule "Never train on a dataset that lacks a documented license and provenance", currently NOT adoptable.** The fix is operator-IT-lead author-contact to obtain a written grant; this is a manual procedural step, not a research question.

**Third: `tdlas_plume_detector` Stage 1 NOT AVAILABLE — structural blocker.**

Reasoning:

- No publicly-distributed permissively-licensed TDLAS point-sensor archive identified. Vendor archives (Picarro, ABB) are MSA-only. Academic publications are per-paper supplementary, not redistributed corpora.
- The head is rule-based DBSCAN; "advancement" means hyperparameter grounding + confidence-proxy calibration, NOT learning a neural head. The required ground truth is per-cluster release-rate annotations — only obtainable via Candidate 6 (per-tenant operator LDAR records) or a synthetic generator extension.

**Fourth path (cross-cutting): Candidate 6 (per-tenant operator LDAR) for either `ogi_plume_unet` or `tdlas_plume_detector`** when a midstream / utility tenant onboards with EPA OOOOa/OOOOb evidence-of-record DPA addendum authorising training-data use. **The most-realistic OPERATIONAL path** — same per-tenant scope constraint as substation Candidate 3 (the resulting trained model is per-tenant, not cross-tenant).

**Candidate 8 (synthetic fallback)** is the explicit default for the heads not advanced via Candidates 1-7. Specifically: the `ogi_plume_unet` synthetic-v1 generator could be extended with multi-frame plume dispersion + CFD rendering + NUC drift + humid-condition cross-talk; the platform's `hyperspectral_plume_detector` and `tdlas_plume_detector` scaffolds could grow their own synthetic generators. Heads stay at current stage regardless of synthetic scale.

---

## Consequences

### Positive

- **Decision framework is documented**, not waiting on the adoption moment. When access lands per head, the operator IT lead + cv-ml lead can run the selection-criteria checklist + cite this ADR rather than re-deriving the framework.
- **Honest license + provenance posture** for every enumerated candidate — no fabricated dataset names; every URL + license + access mechanism is the 2026-05-25 snapshot operator must re-verify at adoption.
- **Per-modality candidate roster honestly reflects asymmetric public-data availability**. Hyperspectral has the cleanest license landscape (Candidate 1 CC-BY 4.0); OGI is materially worse (zero clean-license public corpora identified; Candidate 7 GasVid is best-available pending author-contact); TDLAS is structurally blocked.
- **Cross-references to existing compliance corpus** are explicit: supplier-relationships §4.1 onboarding, intellectual-property §4.2 training-data row, DPA §4 / §10 / §11 per-tenant addendum surfaces, EPA OOOOa/OOOOb / PHMSA 49 CFR 192 jurisdiction anchors.
- **Candidate 8 fallback** is honest: the synthetic-data ceiling is reaffirmed per cv-ml hard rule; operator + cv-ml lead know that staying at current stage is the explicit posture if none of Candidates 1-7 land.

### Negative

- **No selection is made.** Operators reading this ADR get a framework, not an adopted dataset. Adoption requires follow-up ADR(s) per head per dataset.
- **OGI public-corpus license posture is genuinely bad.** Unlike agriculture (which had GWHD CC-BY 4.0 ready off-the-shelf) or substation (which had HuggingFace AndrzejDD Apache-2.0 surface within a multi-agent research pass), methane OGI has zero verified-permissively-licensed public corpora as of 2026-05-25. Stage 1 advancement of the `ogi_plume_unet` head is realistically gated on either (a) Candidate 7 author-contact license clearance, OR (b) Candidate 6 per-tenant operator onboarding. Both are procedural-step blockers, not research blockers.
- **TDLAS is structurally blocked.** No public corpus path exists. The `tdlas_plume_detector` head stays at `-scaffold` indefinitely without per-tenant Candidate 6 data.
- **Hyperspectral advancement is a bigger architectural lift** than OGI. The head is currently rule-based (z-score thresholding); the first neural model is a from-scratch design task, not a "swap the dataset and re-train" GWHD-pattern advancement.
- **Held-out-site validation may require multi-corpus splits**, not single-corpus train/val. Controlled-release corpora (METEC, Stanford NGI) are often single-facility; the cv-ml hard rule requires DIFFERENT sites. Resolution: train on one corpus, validate on another (e.g. train Candidate 1 Stanford, validate Candidate 2 EMIT) — but this means per-head adoptions may need TWO corpus selections, not one.

### Out of scope (for this ADR; explicit follow-ups)

- **Per-head Stage 1 selection ADRs.** Each head's actual Stage 1 selection lands a separate follow-up ADR. The hyperspectral path (Candidate 1 + 2) is the cleanest first-selection target; expected as ADR-0009 when prioritised.
- **`tdlas_plume_detector` advancement strategy.** The structural blocker is independent of this framework; tagged for resolution via per-tenant Candidate 6 onboarding OR via a synthetic generator extension authored under Candidate 8.
- **Held-out-site validation set selection per head.** Per Criterion 7, training corpus AND validation corpus must come from different sites; the validation corpus is a separate selection from the training corpus.
- **EPA OOOOa/OOOOb evidence-of-record integration with the trained model.** Once a head reaches `-prod`, the model's predictions become part of the operator's regulatory-evidence chain (per the methane model card "Regulatory note" sections). The integration mechanics (audit-log event types, provenance preservation, retention) are out-of-scope for this ADR; tagged for the post-`-prod` deployment workstream.
- **Cross-modality fusion.** Some hyperspectral + OGI fusion architectures combine plume column density (hyperspectral) with spatial mask (OGI) for joint quantification. Out-of-scope here; each head advances independently.

---

## Alternatives considered

### Alternative A — Do not adopt any real data; stay at synthetic / rule-based across all three heads permanently

Rejected. The methane model cards' intended-use sections commit the heads to producing operator LDAR punch-list candidates with defensible EPA OOOOa/OOOOb-aligned severity tagging. The publishability gate (`tnv/methane.py`) refuses scaffold/candidate records for customer-facing deliverables. **Staying at synthetic/rule-based permanently means the platform never ships the methane heads to customers** — which would violate the platform's value proposition documented in `CLAUDE.md` ("Oil & gas — methane leak detection (OGI)").

### Alternative B — Adopt Carbon Mapper Candidate 5 despite non-commercial-by-default license

Rejected on commercial-license-incompatibility per Criterion 3. Carbon Mapper's Modified CC BY-SA non-commercial clause is the methane analogue of Agriculture-Vision's research-only-by-default rejection in ADR-0005 Candidate 1. Per-engagement Carbon Mapper commercial agreement would be a separate operator IT lead workstream; not blocking for the public-corpus framework.

### Alternative C — Adopt FLIR Conservator OGI subset via vendor MSA

Considered, partially adopted as part of the "deferred unenumerated" list above. Same posture as ADR-0004 Candidate 5: requires Teledyne FLIR to confirm an OGI-specific subset exists at scale + vendor MSA + per-tenant DPA flow-through. Not blocking for the public-corpus framework but should be reconsidered if Candidate 7 GasVid license never clears AND a tenant doesn't onboard with Candidate 6.

### Alternative D — Adopt GasVid via author-contact license grant before this ADR lands

Considered, not pursued. Author-contact license verification is a procedural step that the operator IT lead initiates AFTER the framework lands, not before — same pattern as ADR-0004's Candidate 2 "academic per-author license terms" posture. The framework documents the candidate; the per-dataset adoption ADR (a future ADR-00xx) lands the author grant once obtained.

### Alternative E — Wait for an industry-consortium OGI corpus to emerge (e.g. METEC + EDF + Stanford NGI consolidated public release)

Considered, rejected. Waiting indefinitely is not a strategy — the framework documents the candidates + selection criteria + per-head Stage 1 path so adoption is reflexive when access lands per head. If a consortium release emerges later, it joins the candidate roster at the next supplier-relationships annual review cadence (Section 7.4 of that framework).

### Alternative F — Skip the framework ADR; jump directly to a Stage 1 selection ADR for hyperspectral

Considered, rejected. Per the ADR-0004 + ADR-0005 sibling pattern, the platform's discipline is: framework first (candidates + criteria + first-adoption analysis), then per-head Stage 1 selection. Skipping the framework would leave the `ogi_plume_unet` + `tdlas_plume_detector` adoption paths undocumented while the hyperspectral path landed — a documentation gap the operator IT lead would have to fill ad hoc at future per-head onboarding. The framework is the durable artefact; per-head selection ADRs are the application of it.

---

## Verification

- **Candidate dataset URLs (verified 2026-05-25 via parallel compliance + cv-ml agent WebSearch + WebFetch pass)**:
  - Stanford 2024-2025 Controlled Methane Releases: `https://purl.stanford.edu/qh001qt3946` (license string "Creative Commons Attribution 4.0 International license (CC BY)" verbatim-verified)
  - NASA EMIT L2B V002: DOI `10.5067/EMIT/EMITL2BCH4PLM.002` (license string "openly shared, without restriction, in accordance with the EOSDIS Data Use and Citation Guidance" verbatim-verified)
  - NASA AVIRIS-NG IS-GEO Benchmark: `https://avirisng.jpl.nasa.gov/benchmark_methane_data.html` (license string not verbatim-extractable)
  - MethaneMapper MHS: `https://github.com/UCSB-VRL/MethaneMapper-Spectral-Absorption-aware-Hyperspectral-Transformer-for-Methane-Detection` (LICENSE file not inspected)
  - Carbon Mapper: `https://carbonmapper.org/data` (Modified CC BY-SA non-commercial)
  - GasVid: arXiv 1904.08500 + ScienceDirect VideoGasNet 2022 (license not on landing page)
  - EPA OGI Performance Study Dataset: `https://catalog.data.gov/dataset/ogi-perfromance-study-dataset` (license page unreachable)

- **License snapshot age**: 2026-05-25. Re-verification required at adoption per Selection Criterion 3 (the ADR-0007 substation case showed 2-day-old snapshots had drifted).

- **Selection-criteria threshold cross-references**:
  - Criterion 1 OGI threshold (1,000 frames × 3 leak-rate decades) cross-references the existing `OgiPlumeDataset` synthetic-v1 baseline (1,000 train + 200 val tiles per the model card).
  - Criterion 1 hyperspectral threshold (100 scenes × 3 emission scales) cross-references the head's "Pending — production data plan" section.
  - Criterion 1 TDLAS threshold (5 events × 50 ppm·m points/event) cross-references `DBSCAN_TDLAS_EPS` / `DBSCAN_TDLAS_MIN_SAMPLES` defaults in `config.py`.
  - Criterion 5 SOC 2 / ISO 27001 attestation cross-references `compliance/frameworks/supplier_relationships.md` §4.1 step 3.
  - Criterion 6 cost cap (USD 25,000 — lower than substation's USD 50,000) reflects the methane public-corpora cost profile (predominantly NASA / academic free-distribution paths).
  - Criterion 7 held-out-site cross-references the cv-ml hard rule + the IRSAD precedent in ADR-0001 + the explicit honest framing that single-facility controlled-release corpora may not naturally satisfy the rule.

- **Integration plan trace** (for the recommended #1 path — Candidate 1 → `hyperspectral_plume_detector`):
  - Step 1: per-dataset adoption ADR (the future ADR-0009 analogue of ADR-0006/0007).
  - Step 2: operator IT lead onboards Stanford Digital Repository per supplier-relationships §4.1.
  - Step 3: download Candidate 1 corpus to `_external/stanford_hyperspectral_methane_2024_2025/` (gitignored per the existing pattern; CC-BY 4.0 attribution string preserved alongside).
  - Step 4: generate `ml/training/oil_gas/methane/data/hyperspectral_stanford_v1/` per ADR-0001 + ADR-0007 format precedents (per-pixel column-density tiles + co-registered plume masks; per-event mass-flux ground truth alongside).
  - Step 5: author `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py` neural variant + trainer at `scripts/train_methane_hyperspectral_stanford.py`.
  - Step 6: train + emit `hyperspectral_plume_detector-0.2.0-candidate` (real-data-trained; still `-candidate` pending held-out-site validation against Candidate 2 EMIT).
  - Step 7: held-out-site validation per the model card "Eval data" section → potential `-shadow` advancement.
  - Step 8: operator IT lead approves + emits `change.merged` with `change_category = "model_version"` per the change-management procedure.

---

## Cross-references

- **Sibling framework ADRs**: `docs/adr/ADR-0004-substation-thermal-anomaly-real-data-adoption.md` (substation framework precedent — same shape); `docs/adr/ADR-0005-agriculture-plant-counter-real-data-adoption.md` (agriculture framework precedent — same shape).
- **Sibling Stage 1 selection ADRs**: `docs/adr/ADR-0006-gwhd-adoption.md` (agriculture GWHD selection); `docs/adr/ADR-0007-substation-component-classifier-first-real-data-adoption.md` (substation HuggingFace AndrzejDD selection). The methane Stage 1 selection — when prioritised — will be a future ADR following the same shape.
- **Solar real-data precedent ADR**: `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md` (IRSAD MIT-licensed adoption; the precedent for license + provenance + adapter discipline; predates the framework-vs-selection ADR split).
- **Model cards**: `ml/cards/oil_gas/methane/ogi_plume_unet.md` "Pending — production data plan" cross-references this ADR; `ml/cards/oil_gas/methane/hyperspectral_plume_detector.md` + `tdlas_plume_detector.md` will be updated similarly when the per-head Stage 1 selection ADRs land.
- **Inference heads**: `ml/inference/oil_gas/methane/models/{ogi_plume_unet,hyperspectral_plume_detector,tdlas_plume_detector}.py`.
- **Training scaffold**: `ml/training/oil_gas/methane/ogi_train.py` (the loader + training loop the adopted OGI dataset plugs into via `OgiPlumeDataset`); `scripts/generate_methane_ogi_synthetic_dataset.py` (the existing synthetic v1 generator).
- **IP framework**: `compliance/frameworks/intellectual_property.md` §4.2 (the training-data IP row(s) to be refreshed at per-head Stage 1 selection).
- **Supplier-relationships framework**: `compliance/frameworks/supplier_relationships.md` §4.1 (universal High-risk supplier onboarding criteria; SOC 2 / ISO 27001 + NDA contract terms); §2 master table (Category 11 Python runtime deps + the implicit 16th Training-data sources category called out in ADR-0004 §263).
- **Vulnerability management**: `compliance/frameworks/vulnerability_management.md` (pip-audit covers `requirements.txt` changes triggered by any new data-loading dependency a future adapter introduces).
- **Jurisdiction reference**: `compliance/jurisdictions/us_federal.md` — "Oil & gas — methane regulation" section (EPA OOOOa/OOOOb 40 CFR Part 60 Subparts + PHMSA 49 CFR 192 + CARB Oil and Gas Methane Regulation + Colorado AQCC Regulation 7 + Regulation 22 implications for Candidate 6 operator-collected imagery).
- **Change management procedure**: `compliance/runbooks/change_management_procedure.md` §8.3 (the `change.merged` audit event with `change_category = "model_version"` that fires at integration-plan Step 8 — no new audit event type required per the existing platform discipline).
- **Audit-doc follow-up**: `docs/compliance/regulatory-threshold-audit-2026-05-22.md` 49th follow-up (the documentation pass that landed this ADR + the parallel `compliance` and `cv-ml` agent research summaries).
