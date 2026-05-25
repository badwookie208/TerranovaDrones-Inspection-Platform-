# ADR-0004: Substation thermal-anomaly real-data adoption — candidate framework

- **Status**: Proposed
- **Date**: 2026-05-23
- **Domain**: Electrical substation — `ml/inference/substation/models/thermal_anomaly_detector.py` + `ml/training/substation/thermal_anomaly_train.py` + `ml/cards/substation/thermal_anomaly_detector.md`
- **Decision-makers**: Platform owner; cv-ml agent (training pipeline); thermography agent (NETA severity standards anchor); compliance agent (training-data IP, NERC CIP / FERC CEII flow-through, supplier-relationships §4.1 onboarding); operator IT lead (per-deployment); per-tenant counsel (where utility-tenant data is the candidate source).

## Honest scope statement — read first

This ADR is a **decision framework**, not a decision. It enumerates the candidate datasets the platform has identified as plausible first-adoption paths for advancing `thermal_anomaly_detector` past the `-candidate` stage ceiling that the synthetic-v1 dataset (per ADR-0002) imposes, plus the selection criteria the platform owner / operator IT lead / per-tenant counsel will apply when access lands.

**This ADR does NOT make the selection.** The selection requires:

1. **Operator IT lead** onboarding the vendor / source per `compliance/frameworks/supplier_relationships.md` §4.1 — including, for any High-risk supplier, SOC 2 Type II OR ISO/IEC 27001 attestation per the §4.1 step 3 universal criteria.
2. **Platform owner** sign-off on cost and integration roadmap.
3. **Per-tenant counsel** review (where the candidate is utility-tenant-collected imagery — see Section "Candidate 3" below; BCSI / CEII implications are per-tenant, not per-platform).
4. **Compliance agent** sign-off that the License + Authorisation Trail row in `compliance/frameworks/intellectual_property.md` §4.2 can be populated truthfully.

The synthetic-data fallback (ADR-0002 generator) continues to be the default training source until real-data adoption lands. The `thermal_anomaly_detector-0.1.0-candidate` checkpoint stays at `-candidate` stage with the model card's "Honest scope" caveat that the head converges to the identity function on the synthetic corpus.

The dataset roster + license terms below reflect **a 2026-05-23 snapshot of publicly known information**. EPRI, FLIR, and academic publishers update their distribution channels frequently; per-deployment counsel review is required before adoption, and the operator IT lead must re-verify each candidate's license + access procedure at the moment of adoption (not at the moment of ADR drafting).

## Context

### Current state

`thermal_anomaly_detector-0.1.0-candidate` is trained against the synthetic-v1 dataset per ADR-0002. The model card (`ml/cards/substation/thermal_anomaly_detector.md`) honestly documents the synthetic-only limitation: "synthetic data lacks the bias signal the head is supposed to learn; the head will converge to the identity function on this corpus. Synthetic-only training reaches `-candidate` stage only — `-shadow` / `-prod` require real operator-confirmed O&M records keyed by bay + date + SCADA load context."

The cv-ml hard rule in the agent persona is unambiguous: **"Never deploy a model without a held-out test set from a *different* site than training data."** The `-candidate` ceiling is the rule's operational expression for the substation thermal-anomaly head.

### Why real-data adoption is uniquely constrained in this domain

Substation thermal imagery is **regulator-restricted** in a way that solar and agriculture are not. Three federal-regulatory layers create the access bottleneck:

- **NERC CIP-011-3 (Cyber Security — Information Protection)**. BCSI (BES Cyber System Information) is a data classification, not a device classification — and substation imagery that reveals component condition, layout, or asset identification typically meets the BCSI test. Per `compliance/jurisdictions/us_federal.md` "Critical infrastructure — NERC CIP" section, every emitted record carries `nerc_cip_classification` propagated unchanged from the upstream extraction. **Any utility-collected thermal imagery used as training data inherits the BCSI default**, which means it must flow through the utility's CIP-004-7 authorised-personnel access process. The platform does not have its own CIP-004-7 process; per-tenant DPA addendum is the only legal route.
- **CIP-004-7 (Personnel & Training)**. Access to BCSI is restricted to the utility's authorised-personnel list. **Training data is not exempt**: a model trained on BCSI imagery carries the BCSI provenance through into model-card lineage. Per the supplier-relationships framework §4.1, "the platform's tenant isolation invariants + DPA flow-through + cv-ml hard rules + per-tenant destruction-certificate procedure are the platform-side enforcement surface" — but enforcement is per-tenant, not platform-default.
- **FERC CEII per 18 CFR § 388.113**. CEII (Critical Energy/Electric Infrastructure Information) is defined as "specific engineering, vulnerability, or detailed design information about proposed or existing critical infrastructure that ... could be useful to a person in planning an attack on critical infrastructure". Substation thermal imagery that identifies a bay AND reveals component condition meets the CEII test. **CEII handling overlays NERC CIP-011 BCSI**: a single image can be both BCSI (from the utility's perspective) and CEII (from FERC's perspective), and both regimes apply.

### Public-dataset scarcity is the second-order consequence

These regulatory layers explain why public substation thermal datasets are scarce. Most thermal imagery lives in **utility internal systems** under CIP-004-7 authorisation gates and never reaches a public-distribution channel. The publicly-available academic + EPRI corpora are RGB / visible-light power-line / distribution / transmission imagery (the EPRI Distribution Inspection Imagery dataset is the largest public corpus and is intentionally **anonymised + EXIF-scrubbed** before release per EPRI's data-stewardship procedure). Thermal-specific substation-equipment datasets exist (see Candidate 4 below) but are smaller, frequently academic, and rarely come with NETA tier ground-truth labels.

### What "advancing past `-candidate`" requires

Per the model card's "Pending — production data plan" section and the synthetic-v1 ADR-0002 "Negative consequences", the bias-correction head needs three things from a real-data corpus to advance past `-candidate`:

1. **Per-component pair feature vectors** matching the head's `FEATURE_DIM = 19` contract (5 raw scalars + 4-way `inspection_load_class` one-hot + 10-way `component_class` one-hot).
2. **Operator-confirmed ground-truth `delta_t_phase_c` scalars** (from utility O&M records keyed by bay + date + SCADA load context — not the rule-based bucketing the inference head emits, but the **operator-corrected** ΔT after the inspector's review).
3. **Held-out-site validation set** from a different substation than the training set — per the cv-ml hard rule. This is what gates `-shadow` advancement.

Synthetic data delivers (1) trivially and (2) only as `raw_delta_t_phase_c + N(0, 0.05)` noise; it cannot deliver (3) at all because every synthetic sample comes from the same generator.

---

## Decision

**TO BE MADE — this ADR documents the candidate options and selection criteria. The selection itself awaits operator IT lead onboarding, platform owner cost approval, per-tenant counsel review (where utility-sourced), and compliance sign-off on the License + Authorisation Trail row in `compliance/frameworks/intellectual_property.md` §4.2.**

The framework below enumerates six candidate datasets the platform has identified, the selection criteria the platform owner / operator IT lead will apply, and the integration plan that ships if a candidate is selected. The expected workflow is: one selection per substation deployment (per-tenant datasets are deployment-scoped); the platform-template `-shadow` checkpoint requires a held-out-site validation pass, which in practice may pull from a **different** dataset than the training corpus.

### Candidate dataset roster

The candidates below were identified via WebSearch on 2026-05-23. URLs + license posture are honest snapshots; per-deployment re-verification is mandatory.

| # | Source | Type | License (snapshot 2026-05-23) | Access mechanism | Estimated size + scope | Cost | NDA / DPA required |
|---|---|---|---|---|---|---|---|
| 1 | **EPRI Power Delivery Inspection Imagery (EPRI10)** | Industry-consortium imagery; partly public (EPRI Distribution Inspection Imagery on IEEE DataPort) + partly EPRI-member-only | Public subset: **EPRI's terms via IEEE DataPort open-access** (anonymised + EXIF-scrubbed); member-only subset: **EPRI member agreement** (utility-funded R&D distribution) | Public subset: download from `https://ieee-dataport.org/open-access/epri-distribution-inspection-imagery` (IEEE DataPort subscription, free with IEEE Society membership). Member subset: operator must be an EPRI member organisation; access via the EPRI member portal at `https://www.epri.com/research/products/...`. | Public Distribution Inspection Imagery: ~30,000 images of overhead distribution infrastructure (NOT primarily substation; NOT primarily thermal — predominantly RGB). EPRI member transmission imagery + thermal subsets: vary; operator must verify with EPRI portfolio P34 / P37 contacts. | Public subset: no cost. Member subset: EPRI annual membership (utility-scale; thousands to hundreds of thousands USD depending on portfolio scope — operator's decision per their EPRI engagement). | Public subset: no NDA (EPRI's anonymisation removes the BCSI surface). Member subset: yes — EPRI member agreement is the contract anchor. |
| 2 | **Academic publication accompanying datasets — substation infrared subset** (e.g., the SciDB-hosted "Infrared Thermal Image Dataset of High Voltage Electrical Power Equipment under Different Operating Conditions"; arXiv 2311.11214 weak-supervision dataset; the IEEE-published T-IR11 6-class equipment dataset) | Academic-research-collaboration datasets | Varies per publication. Many are released **CC-BY 4.0** or **research-only with author contact required** for redistribution. Some carry **no published license** (operator must request from the corresponding author — honest stance: a dataset without a license cannot be adopted per the cv-ml hard rule). | Per-paper: SciDB landing page; arXiv supplementary; IEEE DataPort. Operator must request access from corresponding author for the unpublished-license cases. | SciDB FLIR C5 dataset: 5 equipment classes at 132 kV (circuit breakers, power transformers, surge arresters, disconnectors, wave trap) at varying times-of-day + load conditions. T-IR11: 6 equipment classes (insulators, bushings, transfer switches, lightning arresters, circuit breakers, transformers) at 320×240 px with 11 temperature-based labels. Per-paper sizes typically range 200-5000 thermal frames. | Typically no cost. | Per-author depending on license; CC-BY 4.0 cases require attribution only. |
| 3 | **Per-tenant operator-collected utility O&M imagery** | Utility-internal BCSI imagery; CIP-004-7 authorised personnel only | **Utility-tenant proprietary** — flows through the per-tenant DPA addendum; the platform never owns the licence, the utility tenant authorises specific training-data use per its CIP-011 Information Protection Program. | Per-tenant DPA §10 (cloud sub-services) + §11 (DLP egress) + a per-tenant amendment authorising training-data use under DPA §4 ("The Platform does NOT train production models on Tenant Confidential Data without explicit written authorisation"). | Per-tenant; depends on the utility's flight history. A mid-sized US transmission utility with 50-100 inspected substations × 2 inspections/year × 3 years history × ~100 components per substation = order of 30,000-60,000 labelled component-pair samples. | Per-tenant agreement (typically: no per-data-row cost; embedded in the master inspection MSA). | **Yes**: per-tenant DPA addendum + CIP-004-7 authorisation under the utility's BCSI Information Protection Program + NDA per `compliance/agreements/non_disclosure_agreement_template.md` Section 2 recital 1 (sub-processor onboarding form) and the supplier-relationships §4.1 universal High-risk criterion. |
| 4 | **NIST / IEEE general thermal imagery test suites** (e.g., NIST Thermal Imager Test Method / IEEE PES Substation Inspection benchmarks referenced in the model card's "Eval data" section) | Standards-aligned test corpora | NIST: **U.S. Government public domain**. IEEE benchmarks: typically **CC-BY 4.0** or **research-only** per the IEEE working-group distribution terms. | NIST: nist.gov publication channel. IEEE: working-group distribution (IEEE PES Substation Subcommittee). | Generally smaller-scale test corpora (≤ 1000 frames) intended for calibration / repeatability benchmarking, not for ML training. The IEEE PES corpus is the model card's documented benchmark target. | Typically no cost. | Generally no NDA; attribution per CC-BY where applicable. |
| 5 | **Vendor-bundled reference imagery** (FLIR / Teledyne FLIR's free ADAS Thermal Dataset; Conservator Subscription Software image library) | Vendor-distributed sample imagery | FLIR ADAS Dataset: **free with registration** (the dataset is automotive ADAS-focused, NOT substation; included for honest enumeration only — the **fit is poor** for substation thermal anomaly because thermal-anomaly classes do not transfer between an automotive scene and a substation bay). Conservator subscription: vendor commercial license. | `https://oem.flir.com/solutions/automotive/adas-dataset-form/` for the free ADAS dataset; vendor sales contact for Conservator subscription. | FLIR ADAS expanded dataset: 26,000+ annotated thermal + visible frames (US / England / France day + night) for person / vehicle / traffic classes. NOT applicable to substation classes. Conservator: 1M+ annotated thermal frames across many domains (operator must verify substation-specific subsets). | FLIR ADAS: free. Conservator: vendor-quoted subscription. | FLIR ADAS: registration only. Conservator: vendor MSA + NDA. |
| 6 | **Continued synthetic-data augmentation with domain randomisation** (extension of ADR-0002 generator) | Platform-owner synthetic | **Platform-owner copyright** (same as the existing ADR-0002 generator) | In-repo generator extension at `scripts/generate_substation_thermal_anomaly_synthetic_dataset.py` + a domain-randomisation overlay (ambient ranges, sensor noise, load-percent distribution shifts, emissivity-class jitter). | Scales arbitrarily — generator-bounded. Not a true real-data path. **Documented here as the explicit fallback** when none of Candidates 1-5 land; the head stays at `-candidate` regardless of synthetic scale. | No cost beyond engineer-time. | No NDA. |

### Per-candidate detailed analysis

#### Candidate 1 — EPRI Power Delivery Inspection Imagery (EPRI10 + transmission + distribution subsets)

- **License terms (snapshot 2026-05-23)**: The public **EPRI Distribution Inspection Imagery** dataset on IEEE DataPort is released as **open-access** with EPRI's terms (anonymised + EXIF-scrubbed before release; attribution to EPRI required). The EPRI Power Delivery Inspection Imagery Data Set ("EPRI10") at `https://www.epri.com/thought-leadership/artificial-intelligence/data-sets/3QmA0kn43RnN56uAlbkMHG` is the platform's umbrella program; not all sub-datasets are publicly distributed. **EPRI is filling an industry gap to support public and private sector AI innovation with a dataset consisting of approximately 30,000 images of overhead distribution infrastructure** (per EPRI's published description; verbatim from the EPRI website surface).
- **Sample size + diversity**: Public Distribution Inspection Imagery: ~30,000 images. Coverage is primarily **distribution-level RGB imagery** of overhead poles + crossarms + insulators — **NOT thermographic substation equipment**. The **EPRI Electric Transmission Imagery** competition (IEEE DataPort) covers a transmission H-frame dataset (12,158 drone-collected transmission-structure images; 8,038 public training + 3,445 withheld testing) — again primarily RGB. A thermal substation subset within the EPRI program is **possible but not publicly enumerated** as of the 2026-05-23 snapshot; the operator must verify with EPRI portfolio P37 (Substations) + P34 (Analytics) contacts directly.
- **Annotation quality**: EPRI's public sets are professionally annotated (manual labelling) — high quality for the classes covered (poles, crossarms, insulators, conductor hardware, transformers as visible-light). **NETA tier ground-truth labels are NOT present** — the public EPRI subsets do not carry per-component ΔT measurements or NETA severity tags. The annotation gap is large.
- **Verification status (2026-05-23)**: Public Distribution Inspection Imagery dataset DOI `10.21227/rh5n-xn68` confirmed on IEEE DataPort. The EPRI member-portal pages exist but the substation-thermal subset (if any) requires EPRI member access — operator must verify provenance with their EPRI engagement manager.
- **BCSI/CEII implications**: EPRI's public subset is **already anonymised + EXIF-scrubbed**, which removes most of the bay-identifiable BCSI surface. Operator IT team should still confirm with the EPRI member portal that the public-redistribution language explicitly grants commercial-ML-training rights (EPRI's wording is "to support public and private sector AI innovation"; the platform's interpretation is favourable, but per the cv-ml hard rule "Never train on a dataset that lacks a documented license and provenance", the language must be explicit).
- **Supplier-relationships §3.1 alignment**: EPRI is **not** a Category 8 drone-hardware vendor and is **not** a Category 9 camera-sensor vendor; EPRI is a **research-consortium publisher of derivative imagery**. The NDAA Section 1709 + sanctions sensitivity flags do not apply to EPRI itself — but the **upstream drone-hardware that EPRI used to collect the imagery** may carry NDAA flags (EPRI's distribution-inspection corpus was collected over multiple years with multiple drone vendors). For federal-utility tenants under FAR 52.240-1 / ASDA 2023, the operator IT team must verify EPRI's collection-equipment posture per `compliance/frameworks/supplier_relationships.md` §3.1.

#### Candidate 2 — Academic publication accompanying datasets (substation infrared subset)

- **License terms (snapshot 2026-05-23)**: Highly variable. Examples identified via WebSearch:
  - **SciDB-hosted Infrared Thermal Image Dataset of High Voltage Electrical Power Equipment** (`https://www.scidb.cn/en/detail?dataSetId=e416c488169f484485ad7575dcfc43ce`) — operator must verify license terms on the SciDB landing page (Chinese-academic Science DataBank; licensing varies per dataset).
  - **T-IR11 dataset** referenced in the MDPI 2024 paper (`https://www.mdpi.com/2076-3417/15/1/328`) — published as research-only by default; operator must verify with the corresponding author for commercial redistribution rights.
  - **arXiv 2311.11214 weak-supervision dataset** — the paper documents a dataset but does NOT clearly publish a license; operator must verify provenance with the academic-research lead at the relevant institution.
- **Sample size + diversity**:
  - SciDB FLIR C5 dataset: 5 equipment classes at 132 kV (circuit breakers, power transformers, surge arresters, disconnectors, wave trap) under varying times-of-day + load conditions. Scale not enumerated in the public landing page.
  - T-IR11: 6 equipment classes (insulators, bushings, transfer switches, lightning arresters, circuit breakers, transformers) at 320×240 px with 11 temperature-based labels.
  - Per-paper sizes typically 200-5000 frames. **NONE of the publicly-identified academic datasets reach the 5000-labelled-frames threshold** the selection criteria below set.
- **Annotation quality**: Academic-grade. Most papers publish per-frame bounding-box labels + a small set of component-class labels. **Per-frame ΔT labels (the head's training target) are rare**: SciDB / T-IR11 typically publish equipment-class labels, NOT operator-corrected ΔT_phase scalars.
- **Verification status (2026-05-23)**: SciDB landing page accessible; per-dataset license terms require operator IT lead inspection. T-IR11 / arXiv 2311.11214 license posture unclear from publication metadata — operator must verify provenance with the corresponding authors (e.g., authors at Wuhan University, North China Electric Power University, or other Chinese-academic institutions per the publication record). **Honest stance**: a dataset whose license is not explicit on the publication-host landing page cannot be adopted per the cv-ml hard rule.
- **BCSI/CEII implications**: Academic datasets typically **do not** preserve bay-identifiable metadata (EXIF scrubbed; capture-location anonymised); the BCSI surface is much smaller than utility-collected imagery. CEII is still possible if the imagery is voltage-class-identifiable + component-condition-revealing (per `compliance/jurisdictions/us_federal.md` 18 CFR § 388.113 surface). Operator IT lead should confirm the academic publisher's anonymisation posture before adoption.
- **Supplier-relationships §4.1 alignment**: Academic datasets are typically **not** brought through the supplier register because there is no commercial vendor relationship — the operator IT lead documents the dataset adoption in the per-deployment supplier register with `category = "Training-data source (academic)"` and `risk_level = "Medium"` (the license uncertainty is the dominant risk). For datasets requiring author-contact authorisation, the operator IT lead's record of the request + the author's written grant is the provenance trail.

#### Candidate 3 — Per-tenant operator-collected utility O&M imagery

- **License terms (snapshot 2026-05-23)**: **Per-tenant proprietary**. The utility tenant owns the imagery; the platform processes under the limited license per `compliance/agreements/data_processing_addendum_template.md` §4 ("The Platform does NOT train production models on Tenant Confidential Data without explicit written authorisation"). A per-tenant DPA addendum is the contractual surface that grants training-data use rights for a specific utility tenant.
- **Sample size + diversity**: Per-tenant; depends on the utility's flight history. Rough order-of-magnitude estimate for a mid-sized US transmission utility: 50-100 inspected substations × 2 inspections/year × 3 years of flight history × ~100 components per substation = **30,000-60,000 labelled component-pair samples** (the most realistic single source of substantial labelled real-world training data).
- **Annotation quality**: **Highest of any candidate** when the utility has digitised O&M punch-list records. Per-component pair ΔT readings + NETA tier annotations (where the utility's inspection program follows NETA Table 100.18) + load-context joins to SCADA bay-level data. The dataset format under ADR-0002 already supports this: `features` (float32[19]) + `target` (operator-confirmed ΔT_phase_c) + `severity_class_id` (NETA fused-tier index).
- **Verification status (2026-05-23)**: Per-tenant; verification is the per-tenant DPA addendum process, not a public URL. The operator IT lead initiates the DPA addendum after the utility tenant signs onto the master MSA.
- **BCSI/CEII implications**: **High**. Every per-component pair from a utility-tenant substation is BCSI by default per the utility's CIP-011-3 Information Protection Program. CEII applies in parallel for FERC-jurisdictional facilities per 18 CFR § 388.113. The per-tenant DPA addendum must explicitly authorise: (a) extraction of feature vectors from BCSI imagery; (b) use of feature vectors as training-data corpus; (c) flow-through of the BCSI classification into the trained-model lineage; (d) per-tenant destruction-certificate language for the training corpus at tenant offboarding. **The trained model itself becomes a derivative work whose distribution may be restricted to the utility tenant's authorised-personnel scope** (per CIP-011 derivative-handling) — this is a per-tenant deployment, NOT a cross-tenant trained model.
- **Supplier-relationships §4.1 alignment**: The utility tenant is **not** a supplier — the tenant is the data-controller in DPA terms. The supplier-relationships framework applies if the utility tenant uses a sub-processor (e.g., a third-party O&M record-keeping system that holds the punch-list data) — that sub-processor would need to be onboarded per `compliance/frameworks/supplier_relationships.md` §4.1 universal High-risk criteria (SOC 2 Type II OR ISO 27001 + NDA). The mutual NDA template at `compliance/agreements/non_disclosure_agreement_template.md` Section 2 recital 1 (sub-processor onboarding engagement form) is the contract anchor.

#### Candidate 4 — NIST / IEEE general thermal imagery test suites

- **License terms (snapshot 2026-05-23)**: NIST publications are **U.S. Government public domain**. IEEE working-group benchmark distributions vary — typically **CC-BY 4.0** or **research-only with attribution**; per-working-group verification required. The IEEE PES Substation Subcommittee is the model card's documented benchmark target ("Documented benchmark target: IEEE PES Substation Inspection benchmarks, NETA-tagged defect subset" per the model card "Eval data" section).
- **Sample size + diversity**: Generally smaller-scale (≤ 1000 frames) — intended for calibration / repeatability benchmarking, NOT for ML training. The IEEE PES corpus is designed as a held-out evaluation set, not a training corpus.
- **Annotation quality**: NIST: calibration-grade (per-frame radiometric reference). IEEE PES (per the model card target): NETA-tagged defect subset — best-of-breed for the platform's `severity_class_id` ground truth. But the size is wrong for training: it should remain the **held-out test set**, not the training set.
- **Verification status (2026-05-23)**: NIST Thermal Imager Test Method publication available via nist.gov; IEEE PES Substation Inspection benchmark distribution is via the working-group portal — operator must verify the current distribution channel with the IEEE PES Substation Subcommittee chair at the time of adoption.
- **BCSI/CEII implications**: NIST corpora are designed to be public-distribution-safe (no bay-identifiable metadata). IEEE PES benchmark imagery is typically anonymised before working-group distribution. Both pass the public-distribution screening — but the per-deployment counsel must still verify for federal-customer tenants under FAR 52.240-1 / CEII handling.
- **Supplier-relationships §4.1 alignment**: NIST + IEEE are **standards bodies**, not commercial suppliers. The supplier-relationships framework treats them similarly to OSS community projects (Category 11 reasoning); SOC 2 / ISO 27001 attestations are NOT required for standards-body imagery distributions. Attribution per CC-BY where applicable.

#### Candidate 5 — Vendor-bundled reference imagery

- **License terms (snapshot 2026-05-23)**:
  - **FLIR / Teledyne FLIR free ADAS Thermal Dataset** (`https://oem.flir.com/solutions/automotive/adas-dataset-form/`): free with registration; the dataset is **automotive ADAS-focused** (person / bike / car / motorcycle / bus / train / truck / traffic light / fire hydrant / street sign / dog / skateboard / stroller / scooter), **NOT substation**. **Fit is poor** — included for honest enumeration only.
  - **Teledyne FLIR Conservator subscription** (per the vendor's 2024 announcement at `https://oem.flir.com/about/news/teledyne-flir-launches-conservator-subscription-software-to-accelerate-ai-development-with-thermal-imaging/`): vendor commercial license; Conservator subscribers gain access to application-specific segments of the Teledyne FLIR annotated image library of **more than one million images with more than 100 object label categories**. Substation-specific subsets must be verified directly with FLIR sales.
- **Sample size + diversity**: ADAS dataset: 26,000+ annotated frames (US / England / France day + night), automotive scenes only. Conservator: 1M+ frames across many domains.
- **Annotation quality**: ADAS: production-grade with bounding-box labels. Conservator: per-segment varies.
- **Verification status (2026-05-23)**: ADAS dataset access form confirmed. Conservator subscription pricing requires vendor sales contact.
- **BCSI/CEII implications**: Neither corpus is utility-collected; BCSI / CEII implications are negligible at the dataset level.
- **Supplier-relationships §4.1 alignment**: Teledyne FLIR LLC is **already listed as a Category 9 (camera + thermal sensor hardware) vendor** in `compliance/frameworks/supplier_relationships.md` §3.2 vendor table. Adopting FLIR imagery as a training-data source would extend the FLIR relationship into a **Category 11-adjacent supplier role** (training-data source); the operator IT lead must onboard the new role per supplier-relationships §4.1. **Honest framing**: the ADAS dataset's poor fit for substation thermal anomaly means this candidate is a low-probability path; Conservator is a higher-probability path but requires the vendor to confirm a substation-specific subset exists.

#### Candidate 6 — Continued synthetic-data augmentation with domain randomisation

- **License terms**: **Platform-owner copyright** (same as the existing ADR-0002 generator).
- **Sample size + diversity**: Scales arbitrarily — bounded by engineer-time and storage. Domain-randomisation overlay would expand the per-sample feature distribution to cover: ambient temperature ranges (-20 to +45 °C), sensor noise (NETD ranging 50-150 mK), load-percent distribution shifts (30-100 %), emissivity-class jitter (per-material ε ± 0.05).
- **Annotation quality**: Synthetic — by construction, the ground-truth target is the generator's input, not an operator-corrected ΔT. The bias-correction signal remains absent.
- **Verification status**: Self-verifying via the generator's MANIFEST.json + the existing per-sample invariant.
- **BCSI/CEII implications**: None — synthetic data is platform-owner-copyright and carries no BCSI / CEII lineage.
- **Supplier-relationships §4.1 alignment**: No supplier — in-repo.

**Honest scope on Candidate 6**: this is **not a true real-data path**. The head cannot advance past `-candidate` regardless of synthetic-corpus scale, because the cv-ml hard rule is unambiguous about the held-out-site-from-different-site requirement. Candidate 6 is documented here as the **default fallback** for as long as Candidates 1-5 fail to land — the model stays at `-candidate`, and the synthetic corpus continues to be the training source, but the operator + cv-ml lead know that this is the placeholder posture, not the destination.

### Selection criteria

A candidate dataset must satisfy **all** of the following to be selected:

| # | Criterion | Threshold | Owner |
|---|---|---|---|
| 1 | **Minimum sample size** | ≥ 5000 labelled component-pair samples covering ≥ 3 voltage classes (typically 69 kV / 138 kV / 230 kV or equivalent) | cv-ml |
| 2 | **Annotation completeness** | Per-component pair feature vectors matching `FEATURE_DIM = 19` + per-pair `target` ΔT_phase_c (operator-confirmed) + per-pair `severity_class_id` (NETA tier index 0..4) | cv-ml + thermography |
| 3 | **License compatibility** | License explicit on publication-host landing page or vendor agreement; permissive enough for the platform's BSD-permissive code license (CC-BY 4.0, MIT, Apache 2.0, U.S. public domain, EPRI's public-distribution language all qualify; LGPL-flavoured data licenses are acceptable per the platform's existing `simplekml` precedent in `compliance/frameworks/intellectual_property.md` §3.3; research-only-by-default licenses are NOT compatible with commercial deployment without a separate agreement) | compliance |
| 4 | **BCSI / CEII compliance pathway documented** | Per-deployment: either (a) the dataset is publicly distributed + anonymised + EXIF-scrubbed (Candidates 1, 2, 4, 5); OR (b) per-tenant DPA addendum executes (Candidate 3) with explicit training-data authorisation language + CIP-004-7-authorised access + per-tenant destruction-certificate language | compliance + per-tenant counsel |
| 5 | **Vendor SOC 2 / ISO 27001 attestation** (where applicable) | For commercial vendors only (Candidates 1 EPRI member subset, 5 FLIR Conservator): SOC 2 Type II OR ISO/IEC 27001 (2013 or 2022) attestation within 12 months of issuance per `compliance/frameworks/supplier_relationships.md` §4.1 step 3 universal High-risk criterion. Standards-body + academic + public-domain candidates exempt. | operator IT lead |
| 6 | **Cost cap** | First-year adoption cost ≤ **USD 50,000** as a rough order of magnitude (operator IT lead approves above this floor; platform owner approves above USD 100,000) | platform owner + operator IT lead |
| 7 | **Held-out-site validation set** | The training corpus AND a held-out validation corpus from a **different** site / utility / publication — per the cv-ml hard rule. Validation set may come from a different Candidate than training (e.g., train on Candidate 3 utility A, validate on Candidate 3 utility B; or train on Candidate 1 EPRI member subset, validate on Candidate 4 IEEE PES corpus) | cv-ml |
| 8 | **NDAA / supplier-relationships §3.1 alignment** (where applicable) | For collection-equipment-traceable datasets (Candidate 1 EPRI; Candidate 3 utility O&M): the operator IT lead confirms the collection-drone vendor posture is acceptable under the per-tenant ASDA / FAR 52.240-1 / NDAA Section 1709 determination. NIST / IEEE / FLIR datasets exempt (no upstream drone-hardware traceability). | operator IT lead |

### First-adoption analysis — which candidate is the most realistic first path

**Most realistic: Candidate 3 (per-tenant operator-collected utility O&M imagery).**

Reasoning:

- **Sample size**: Candidate 3 is the only candidate that plausibly hits the ≥ 5000 component-pair threshold without aggregating multiple sub-candidates.
- **Annotation completeness**: Candidate 3 is the only candidate that natively delivers operator-confirmed ΔT_phase + NETA tier labels keyed to per-component pairs. Candidates 1, 2, 4, 5 deliver imagery; they do NOT deliver operator-corrected ΔT labels.
- **Held-out-site validation**: Candidate 3 supports it naturally — a utility tenant with N inspected substations can split N-1 / 1 for held-out-site.
- **License + compliance**: Candidate 3 is **the most procedurally heavy** but the **most operationally workable**: the per-tenant DPA addendum is a known contract surface, the BCSI / CEII implications are familiar to utility counsel, and the platform's tenant isolation invariants already constrain the data flow.
- **Cost**: Candidate 3 is embedded in the master MSA — no separate per-data-row cost.
- **Honest caveat**: the resulting trained model is **per-tenant**, not cross-tenant. Candidate 3 produces a model whose deployment scope is the originating utility tenant; building a cross-tenant model would require either (a) multiple Candidate 3 adoptions with explicit cross-tenant aggregation authorisation per DPA §4 (the platform's current posture refuses this absent affirmative authorisation), OR (b) a Candidate 1 (EPRI member subset) corpus that crosses utilities by virtue of the EPRI consortium pooling.

**Second-most realistic: Candidate 1 EPRI member subset (when the operator's utility tenant is an EPRI member).** This is the cleanest cross-utility corpus, but it requires the EPRI member relationship + operator verification of the substation-thermal subset's existence + size.

**Third: Candidate 2 academic datasets** as **augmentation** (not primary training) — useful for diversifying the per-component feature distribution if license terms allow.

**Candidate 4** is the natural held-out evaluation set under Criterion 7, NOT a primary training source.

**Candidates 5 + 6** are documented for completeness; neither is a realistic primary path today.

---

## Consequences

### Positive

- **Decision framework is documented**, not waiting on the adoption moment. When access lands, the operator IT lead + cv-ml lead can run the selection-criteria checklist + cite this ADR rather than re-deriving the framework.
- **Honest license + provenance posture** for every enumerated candidate — no fabricated dataset names; every URL + license + access mechanism is the 2026-05-23 snapshot operator must re-verify at adoption.
- **Cross-references to the platform's existing compliance corpus** are explicit: supplier-relationships §4.1 onboarding, intellectual-property §4.2 training-data row, DPA §4 / §10 / §11 per-tenant addendum surfaces, NDA template Section 2 recital 1, NERC CIP-011-3 / 004-7 / 18 CFR § 388.113 jurisdiction anchors.
- **Candidate 6 fallback** is honest: the synthetic-data ceiling is reaffirmed, and the operator + cv-ml lead know that staying at `-candidate` is the explicit posture as long as Candidates 1-5 fail to land.

### Negative

- **No selection is made.** Operators reading this ADR get a framework, not an adopted dataset. Adoption requires a follow-up ADR (per-dataset, per-tenant where utility-sourced) once access lands.
- **The most realistic path (Candidate 3) is per-tenant** — the platform does not get a cross-tenant trained model from Candidate 3; each utility tenant adoption produces a per-tenant model. Cross-tenant aggregation is contractually forbidden absent affirmative authorisation per DPA §4.
- **Candidate enumeration is non-exhaustive.** New academic datasets land regularly; new EPRI member subsets may appear; vendor reference imagery rosters shift. The candidate roster will need refresh per the supplier-relationships annual review cadence (Section 7.4 of that framework).
- **License verification snapshot ages.** A dataset that was open-access on 2026-05-23 may move behind a paywall (the "ICS-CERT → CISA" migration pattern documented in the threat-intel runbook is the precedent — distribution channels migrate). Re-verification at adoption is mandatory; the platform commits to this verification via Selection Criterion 3.

### Out of scope (for this ADR; explicit follow-ups)

- **Per-dataset adoption decisions.** A separate follow-up ADR per adopted dataset lands the actual selection + vendor onboarding + DPA amendment + IP framework §4.2 row refresh.
- **Per-tenant deployment-scope contracts.** Candidate 3 adoption requires a per-tenant DPA addendum; that addendum is a tenant-counsel + operator-IT-lead engagement, NOT a platform-template artefact.
- **Active-learning / label-correction passes** on real-data labels. Per the IRSAD weak-label precedent in ADR-0001, real datasets may carry their own label-noise patterns that the platform should document at adoption. Tagged for the per-dataset adoption ADR.
- **Cross-tenant model aggregation.** Per DPA §4 + cv-ml hard rule + working agreement #2 (tenant isolation is non-negotiable), the platform does NOT aggregate per-tenant models across utility tenants without affirmative per-tenant authorisation. Cross-tenant aggregation is permanently out of scope absent explicit consent.
- **NETA fused-tier reviewer sign-off.** The fused four-tier encoding carries an unresolved `TODO` in `ml/inference/substation/config.py` (per ADR-0002 Verification section). Real-data adoption does NOT unblock the NETA reviewer sign-off — they remain separate work items.

---

## Alternatives considered

### Alternative A — Do not adopt any real data; stay at `-candidate` permanently

Rejected. The model card's intended-use section commits the head to producing utility O&M punch-list candidates with defensible NETA severity tagging. The publishability gate (`tnv/substation.py`) refuses scaffold / candidate records for customer-facing deliverables. **Staying at `-candidate` permanently means the platform never ships the substation thermal-anomaly head to customers** — which would violate the platform's value proposition documented in `CLAUDE.md` ("Electrical substations — component thermal inspection, corona/arcing, vegetation encroachment.").

### Alternative B — Wait for an industry-consortium open dataset to emerge

Rejected. The EPRI corpora are the closest thing today; the public subsets are RGB-distribution-focused, not thermal-substation. Waiting indefinitely for an open thermal-substation corpus to land is not a strategy — the platform must instead enumerate the candidates + selection criteria + first-adoption path so adoption is reflexive when access lands.

### Alternative C — Adopt the FLIR ADAS dataset for transfer-learning bootstrap

Rejected. The ADAS dataset is automotive-scene-focused; transfer learning from automotive thermal classes (person, vehicle, traffic light) to substation thermal classes (transformer, bushing, disconnect switch, insulator string) is a **plausible** academic experiment but is **not** how the platform reaches `-shadow`. The held-out-site validation rule requires real substation data, not transfer-learned features.

### Alternative D — Build a synthetic-real hybrid pipeline now

Considered, partially adopted as Candidate 6. Documented here as the fallback; the head stays at `-candidate` regardless. A hybrid pipeline (synthetic pretrain → real-data fine-tune, per the IRSAD two-stage pattern documented in ADR-0001's "Out of scope" section) is a sensible engineering choice **once** real data lands — but is not a substitute for the real-data adoption itself.

---

## Verification

- **Candidate dataset URLs (verified 2026-05-23 via WebSearch)**:
  - EPRI Distribution Inspection Imagery: `https://ieee-dataport.org/open-access/epri-distribution-inspection-imagery` (DOI `10.21227/rh5n-xn68`).
  - EPRI Electric Transmission Imagery: `https://ieee-dataport.org/competitions/epri-electric-transmission-imagery`.
  - EPRI10 program landing: `https://www.epri.com/thought-leadership/artificial-intelligence/data-sets/3QmA0kn43RnN56uAlbkMHG`.
  - SciDB substation infrared dataset: `https://www.scidb.cn/en/detail?dataSetId=e416c488169f484485ad7575dcfc43ce`.
  - arXiv weak-supervision substation dataset: `https://arxiv.org/pdf/2311.11214`.
  - MDPI improved YOLOv8 substation IR paper (T-IR11 reference): `https://www.mdpi.com/2076-3417/15/1/328`.
  - FLIR ADAS Thermal Dataset: `https://oem.flir.com/solutions/automotive/adas-dataset-form/`.
  - FLIR Conservator subscription announcement: `https://oem.flir.com/about/news/teledyne-flir-launches-conservator-subscription-software-to-accelerate-ai-development-with-thermal-imaging/`.
- **License terms snapshot age**: 2026-05-23. Re-verification required at adoption per Selection Criterion 3.
- **Selection-criteria threshold cross-references**:
  - Criterion 2 annotation completeness cross-references `ThermalAnomalyBiasCorrectionHead.FEATURE_DIM = 19` at `ml/training/substation/thermal_anomaly_train.py` + the NETA fused-tier index at `ml/inference/substation/config.py::NETA_SEVERITY_TIERS`.
  - Criterion 5 SOC 2 / ISO 27001 attestation cross-references `compliance/frameworks/supplier_relationships.md` §4.1 step 3.
  - Criterion 6 cost cap is consistent with the supplier-relationships framework's "no automated TPRM platform" posture in §7.1 (operator IT lead approves vendor cost decisions per-deployment).
  - Criterion 7 held-out-site cross-references the cv-ml agent hard rule + the IRSAD precedent in ADR-0001.
- **Integration plan trace**:
  - Step 1: per-dataset ADR amendment.
  - Step 2: operator IT lead onboards per supplier-relationships §4.1.
  - Step 3: per-tenant DPA addendum (Candidate 3 only).
  - Step 4: generate `ml/training/substation/data/thermal_anomaly_real_v1/` matching the ADR-0002 `.npz` format (same FEATURE_DIM = 19 + same severity_class_id encoding so the existing loader composes unchanged).
  - Step 5: train + emit `thermal_anomaly_detector-0.2.0-candidate` (real-data-trained; still `-candidate` pending held-out-site validation).
  - Step 6: held-out-site validation per the model card "Eval data" section → `-shadow` advancement.
  - Step 7: operator IT lead approves + emits `change.merged` with `change_category = "model_version"` per the change-management procedure.

---

## Cross-references

- Companion format ADR: `docs/adr/ADR-0002-substation-thermal-anomaly-dataset-format.md` (the format decision this ADR builds on; same `.npz` per-sample layout + same NETA fused-tier encoding).
- Solar real-data precedent ADR: `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md` (IRSAD MIT-licensed adoption; the precedent for license + provenance + adapter discipline).
- Sibling agriculture ADR: `docs/adr/ADR-0005-agriculture-plant-counter-real-data-adoption.md` (same framework structure for the agriculture domain).
- Model card: `ml/cards/substation/thermal_anomaly_detector.md` — "Pending — production data plan" section cross-references this ADR.
- Inference head: `ml/inference/substation/models/thermal_anomaly_detector.py` (the consumer of the trained head's predictions; rule-based NETA bucketer that the head's scalar ΔT prediction feeds).
- Training scaffold: `ml/training/substation/thermal_anomaly_train.py` (the loader + training loop the adopted dataset plugs into).
- NETA fused-tier constant: `ml/inference/substation/config.py::NETA_SEVERITY_TIERS`.
- IP framework: `compliance/frameworks/intellectual_property.md` §4.2 (the training-data IP row to be refreshed at per-dataset adoption).
- Supplier-relationships framework: `compliance/frameworks/supplier_relationships.md` §4.1 (universal High-risk supplier onboarding criteria; SOC 2 / ISO 27001 + NDA contract terms); §2 master table (a 16th category — "Training-data sources" — is implicit in this ADR's framing and the supplier-relationships annual review may make it explicit per the framework's Section 7.4 review-cadence triggers).
- Independent security review roadmap: `compliance/frameworks/independent_security_review_roadmap.md` §2 (SOC 2 Type II + ISO 27001 expectations for vendor data); the platform's own posture is "documented intent" (0/6 dimensions completed) — vendor attestations are required even though the platform itself does not yet hold them.
- DPA template: `compliance/agreements/data_processing_addendum_template.md` §4 (no training on Tenant Confidential Data without explicit authorisation); §10 (cloud sub-services where Candidate 1 EPRI member portal or Candidate 5 Conservator subscription apply); §11 (DLP egress).
- NDA template: `compliance/agreements/non_disclosure_agreement_template.md` Section 2 recital 1 (sub-processor onboarding engagement form — the contract anchor for Candidate 3 utility tenant's sub-processor sub-relationships).
- Jurisdiction reference: `compliance/jurisdictions/us_federal.md` — "Critical infrastructure — NERC CIP" + "Critical infrastructure — FERC CEII" sections (NERC CIP-011-3 BCSI + CIP-004-7 access + 18 CFR § 388.113 CEII implications for Candidate 3 utility-sourced imagery).
- Change management procedure: `compliance/runbooks/change_management_procedure.md` §8.3 (the `change.merged` audit event with `change_category = "model_version"` that fires at integration plan Step 7 — no new audit event type per the brief's hard constraint).
- Audit-doc follow-up: `docs/compliance/regulatory-threshold-audit-2026-05-22.md` thirty-fifth follow-up (the documentation pass that landed this ADR + the sibling ADR-0005).
