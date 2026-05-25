# ADR-0005: Agriculture plant-counter real-data adoption — candidate framework

- **Status**: Proposed
- **Date**: 2026-05-23
- **Domain**: Agriculture — `ml/inference/agriculture/models/plant_counter.py` + `ml/training/agriculture/plant_counter_train.py` + `ml/cards/agriculture/plant_counter.md`
- **Decision-makers**: Platform owner; cv-ml agent (training pipeline); compliance agent (training-data IP, CIPSEA / 7 U.S.C. § 2276 flow-through, supplier-relationships §4.1 onboarding); operator IT lead (per-deployment); per-tenant counsel (where farmer / agronomist data is the candidate source).

## Honest scope statement — read first

This ADR is a **decision framework**, not a decision. It enumerates the candidate datasets the platform has identified as plausible first-adoption paths for advancing `plant_counter` past the `-candidate` stage ceiling that the synthetic-v1 dataset (per ADR-0003) imposes, plus the selection criteria the platform owner / operator IT lead / per-tenant counsel will apply when access lands.

**This ADR does NOT make the selection.** The selection requires:

1. **Operator IT lead** onboarding the vendor / source per `compliance/frameworks/supplier_relationships.md` §4.1 — including, for any High-risk supplier, SOC 2 Type II OR ISO/IEC 27001 attestation per the §4.1 step 3 universal criteria.
2. **Platform owner** sign-off on cost and integration roadmap.
3. **Per-tenant counsel** review (where the candidate is farmer-collected imagery — see Candidate 6 below; CIPSEA / farmer-confidential implications are per-tenant, not per-platform).
4. **Compliance agent** sign-off that the License + Authorisation Trail row in `compliance/frameworks/intellectual_property.md` §4.2 can be populated truthfully.

The synthetic-data fallback (ADR-0003 generator) continues to be the default training source until real-data adoption lands. The `plant_counter-0.1.0-candidate` checkpoint stays at `-candidate` stage with the model card's "Honest scope" caveat that the head learns to count green ellipses on a soil background and that real lighting / soil-texture / row-geometry / weed / lodging variance are not modelled.

The dataset roster + license terms below reflect **a 2026-05-23 snapshot of publicly known information**. Agriculture-Vision, TerraSentia, and academic plant-counting datasets update their distribution channels frequently; per-deployment counsel review is required before adoption, and the operator IT lead must re-verify each candidate's license + access procedure at the moment of adoption (not at the moment of ADR drafting).

**Honest framing — Agriculture-Vision research-only-by-default**: the most prominent publicly-available aerial agriculture dataset (Agriculture-Vision / Intelinair) is **research-only by default for the published distribution**. Per the platform's IP framework §4.2: "Research-only by default; commercial use requires a separate agreement." A per-engagement license agreement with Intelinair is required for commercial deployment use. Selection Criterion 3 makes this explicit — Agriculture-Vision adoption requires either (a) Intelinair counter-signing a commercial-use grant, OR (b) restricting platform use to "research" workflows that operator + tenant + counsel agree constitute research under Intelinair's license definition.

## Context

### Current state

`plant_counter-0.1.0-candidate` is trained against the synthetic-v1 dataset per ADR-0003. The model card (`ml/cards/agriculture/plant_counter.md`) honestly documents the synthetic-only limitation: "synthetic tiles are green ellipses on a soil background — they do not carry real lighting / soil-texture / row-geometry / weed / lodging variance. Synthetic-only training reaches `-candidate` stage only — `-shadow` / `-prod` require real labelled UAV captures."

The cv-ml hard rule in the agent persona is unambiguous: **"Never deploy a model without a held-out test set from a *different* site than training data."** The `-candidate` ceiling is the rule's operational expression for the agriculture plant-counter head.

### Why the agriculture domain has more candidates than substation

Agriculture imagery sits under a **different** regulatory regime than substation imagery, with a **different** confidentiality posture:

- **Public-dataset abundance is higher**. Academic UAV-plant-counting work is a long-running research area (TasselNet, MTC-UAV, MTDC, GWHD, Agriculture-Vision, Plant Phenotyping Datasets, Extended Agriculture-Vision). Many datasets exist with documented licenses (CC-BY 4.0, MIT, Apache 2.0, dataset-author-published research-only terms).
- **Per-farm confidentiality is the analogue of BCSI**, but operationally different. The platform's `data_classification = "farmer_confidential"` default in `ml/inference/agriculture/record.py::_VALID_DATA_CLASSIFICATIONS` matches the per-farm sensitivity. Per `compliance/jurisdictions/us_federal.md` "Privacy / data — federal" section: "USDA NASS / CIPSEA: per-farm reported data is protected by 7 U.S.C. § 2276 and the Confidential Information Protection and Statistical Efficiency Act of 2018 (CIPSEA, Pub. L. 115-435). Per-farm data submitted to NASS is non-disclosable; willful disclosure carries criminal penalties up to a $250,000 fine and 5 years' imprisonment per employee/agent. The platform does NOT submit data to NASS automatically; tenant isolation is the operational control."
- **CIPSEA applies to NASS-submitted data, NOT to operator-collected UAV imagery in general**. A farmer-collected UAV ortho is **commercially sensitive** (replant / seed-spend decisions are competitive) and the platform treats it as `farmer_confidential` by default, but CIPSEA's criminal penalty surface fires when data is submitted to NASS, not at the per-farm UAV capture event. Per-tenant DPA + working agreement #2 (tenant isolation) is the operational control.
- **No federal regulator gatekeeps the academic-dataset path** the way NERC CIP gatekeeps substation imagery. Agriculture's regulatory layer is operator-confidentiality + USDA NASS / RMA recordkeeping (per the model card "Compliance / privacy note" section) — not a CIP-004-7 authorised-personnel access gate.

### Why this still does not unblock commercial adoption automatically

The license-complexity gap is the dominant constraint in agriculture. Three specific patterns repeat:

- **Research-only-by-default licenses.** Agriculture-Vision is the canonical example: the published distribution is research-only by default per Intelinair's terms; commercial use requires a separate per-engagement agreement. This is widespread among academic-publication-accompanying datasets.
- **Author-contact-required redistribution.** TasselNet / MTC / MTDC / MTC-UAV are explicit: commercial use requires contacting the corresponding author (Prof. Zhiguo Cao per the TasselNet paper). The platform cannot assume blanket commercial rights.
- **Per-farm confidentiality flow-through for operator-collected imagery.** Per the platform's `farmer_confidential` default + working agreement #2, the platform does NOT aggregate per-farm data across operator-tenants without explicit consent. The DPA §4 language is the contract-level anchor.

### What "advancing past `-candidate`" requires

Per the model card's "Real-data candidates (future, under license review)" section and the synthetic-v1 ADR-0003 "Negative consequences", the plant-counter head needs three things from a real-data corpus to advance past `-candidate`:

1. **Per-tile UAV imagery** matching the head's input shape contract — `(B, in_channels, H, W)` float32 RGB in roughly `[0, 1]` (the inference adapter divides by 255 if `red.max() > 1.5`).
2. **Per-tile density-map ground truth** OR per-tile plant-count annotations (point annotations or bounding boxes acceptable but require pre-processing to density-map representation; the Gaussian-kernel-per-centroid synthesis pattern in `scripts/generate_agriculture_plant_counter_synthetic_dataset.py` is the precedent).
3. **Held-out-site validation set** from a different geographic region than the training set — per the cv-ml hard rule. The model card's "Eval data" section already documents this: "Held-out site protocol: train on Florida, test on Indiana (or any geographically disjoint set)."

Synthetic data delivers (1) trivially and (2) only as green-ellipse-on-soil density maps; it cannot deliver (3) at all.

---

## Decision

**TO BE MADE — this ADR documents the candidate options and selection criteria. The selection itself awaits operator IT lead onboarding, platform owner cost approval, per-tenant counsel review (where farmer-sourced), and compliance sign-off on the License + Authorisation Trail row in `compliance/frameworks/intellectual_property.md` §4.2.**

The framework below enumerates seven candidate datasets the platform has identified, the selection criteria the platform owner / operator IT lead will apply, and the integration plan that ships if a candidate is selected. The expected workflow is: one or more selections per agriculture deployment (cross-tenant trained models are permissible when training corpus license terms allow — distinct from substation where Candidate 3 is per-tenant by construction).

### Candidate dataset roster

The candidates below were identified via WebSearch on 2026-05-23. URLs + license posture are honest snapshots; per-deployment re-verification is mandatory.

| # | Source | Type | License (snapshot 2026-05-23) | Access mechanism | Estimated size + scope | Cost | NDA / DPA required |
|---|---|---|---|---|---|---|---|
| 1 | **Agriculture-Vision** (Intelinair Inc., UIUC collaboration) | Aerial agricultural-imagery dataset | **Intelinair-published terms** — research-only by default per the IP framework §4.2; commercial use requires separate per-engagement agreement with Intelinair. Terms-of-use PDF at `https://agriculture-vision.intelinair.com/Agriculture-Vision+Dataset+Terms+of+Use.pdf`. AWS Open Data registry: `https://registry.opendata.aws/intelinair_agriculture_vision/`. | AWS S3 bucket (open data registry) for research-use download. Commercial use: per-engagement contact with Intelinair. | 21,061 RGB-NIR aerial images of US farmlands captured 2017-2019 at up to 10 cm/pixel; 9 agricultural pattern classes annotated by agronomy experts. **Plant-count annotations are NOT present** — the dataset is segmentation-focused (anomaly classes: cloud shadow, double plant, drydown, end row, nutrient deficiency, planter skip, storm damage, water, waterway). Usability for density-map regression requires adaptation (e.g., distillation against operator-labelled count subsets). | Research subset: no cost. Commercial license: per-engagement quoted by Intelinair. | Research: no NDA. Commercial: Intelinair commercial license agreement. |
| 2 | **TerraSentia derivatives** (EarthSense Inc. / UIUC Center for Digital Agriculture / RIPE project) | Under-canopy + UAV-overhead agricultural data | **Per-publication; no consolidated public dataset distribution**. TerraSentia is primarily a robotic-data-collection platform (autonomous under-canopy phenotyping); EarthSense partners with breeders (e.g., Corteva phenotyping milestone) under per-engagement commercial agreements. UAV-overhead derivatives are author-publication-bound (no consolidated open dataset). | Per-paper request to corresponding authors at UIUC AIFARMS or EarthSense Inc. directly. | Per-publication; varies widely. EarthSense's Corteva engagement collected data from ~200,000 maize plots over 5 years across 142 fields, but that corpus is **commercial-proprietary**, not publicly redistributed. Public TerraSentia-derived datasets are small academic-publication accompanies. | Per-engagement; EarthSense commercial license terms apply for the proprietary corpus. | Likely yes for commercial corpus; per-paper for academic subsets. |
| 3 | **GWHD — Global Wheat Head Detection** (international collaboration; multiple universities) | Aerial wheat-head-detection dataset | **CC-BY 4.0** (verified 2026-05-23 — "The dataset is released under the Attribution License (CC BY 4.0)" per the published Plant Phenomics paper at `https://spj.science.org/doi/10.34133/2020/3521852` + arXiv 2005.02162). | Download from `http://www.global-wheat.com/` + Kaggle competition channel + Dataset Ninja mirror. | ~6000 images at 1024×1024 px (some sources cite 4948 images), 300,000+ distinct wheat heads with bounding-box annotations; collected across 11 countries + 44 measurement sessions. Bounding-box format requires pre-processing to density-map representation. **Crop coverage is wheat-only**; corn / soybean / cotton / sorghum are NOT covered. | No cost. | No NDA. Attribution per CC-BY 4.0. |
| 4 | **TasselNet / MTC / MTDC / MTC-UAV family** (Cao et al., Huazhong University of Science and Technology + collaborators) | Maize-tassel-counting datasets | **Per-author terms**. The TasselNet paper (Lu et al., Plant Methods 2017) documents the MTC dataset (361 field images, China, 2010-2015, with manually-labelled dotted annotations). For commercial use of TasselNet, interested parties should contact Prof. Zhiguo Cao directly (per the TasselNet GitHub README). MTDC adds bounding-box annotations on top of MTC. MTC-UAV captures via DJI Mavic 2 Pro at 12.5 m altitude. | GitHub repositories (`poppinace/mtc`, `Ye-Sk/MTDC-UAV`); per-paper data-release links; author contact for commercial use. | MTC: 361 field images. MTC-UAV: small per-paper-sized UAV dataset captured at China Agricultural University. MTDC: 361 MTC-derived + bounding-box annotations. **Coverage is maize tassels** — appropriate for late-season corn but not for stand-count (V3-V8) which is the model card's primary use case. | No cost for research. Commercial: per-author quoted. | Per-author. |
| 5 | **Plant Phenotyping Datasets (PPD) — Aberystwyth + Multi-modality (MSU-PID)** | Multi-modal plant-phenotyping imagery | **Per-dataset terms** at `https://www.plant-phenotyping.org/datasets-home`. The Aberystwyth National Plant Phenomics Centre publishes datasets under per-publication licenses; MSU-PID is a multi-modality plant imagery database (fluorescence, infrared, RGB color, depth) — primarily controlled-environment imaging, **NOT UAV-overhead**. | Plant Phenotyping Datasets website + per-dataset publication channels. | Per-dataset; typically smaller-scale phenotyping research corpora. **UAV-overhead components are minimal**; the dataset family is primarily greenhouse / growth-chamber multi-modal imaging. Adaptation to UAV-overhead plant counting is research-grade, not production-grade. | Typically no cost. | Per-dataset. |
| 6 | **Per-tenant operator-collected farmer-confidential UAV imagery + ground-truth counts** | Operator-tenant proprietary | **Per-tenant proprietary**. The agriculture operator (farmer / agronomist) owns the imagery; the platform processes under the limited license per DPA §4. A per-tenant DPA addendum authorises training-data use under DPA §4. | Per-tenant DPA §10 (cloud sub-services) + §11 (DLP egress) + a per-tenant amendment authorising training-data use under DPA §4. | Per-tenant; depends on the operator's flight history. A mid-sized US-Midwest agriculture operator with 5000 acres × 2 UAV flights/season × 3 seasons × ~50 tiles/100 acres = order of 15,000-30,000 labelled UAV tiles **if** the operator collects ground-truth stand counts at the same density. The ground-truth count is the rate-limiting factor (UAV imagery scales easily; per-tile point annotations are labour-intensive). | Per-tenant agreement (typically: no per-data-row cost; embedded in master MSA). | **Yes**: per-tenant DPA addendum + `farmer_confidential` flow-through + NDA per `compliance/agreements/non_disclosure_agreement_template.md` Section 2 recital 1. |
| 7 | **Continued synthetic-data augmentation with field-condition domain randomisation** (extension of ADR-0003 generator) | Platform-owner synthetic | **Platform-owner copyright** (same as the existing ADR-0003 generator). | In-repo generator extension at `scripts/generate_agriculture_plant_counter_synthetic_dataset.py` + a field-condition randomisation overlay (lighting variation, soil-texture heterogeneity, row geometry, weed interference, lodging shadows). | Scales arbitrarily — generator-bounded. Not a true real-data path. **Documented here as the explicit fallback** when none of Candidates 1-6 land; the head stays at `-candidate` regardless of synthetic scale. | No cost beyond engineer-time. | No NDA. |

### Per-candidate detailed analysis

#### Candidate 1 — Agriculture-Vision (Intelinair Inc., UIUC collaboration)

- **License terms (snapshot 2026-05-23)**: **Research-only by default per the Intelinair-published Terms of Use**. Verified URL: `https://agriculture-vision.intelinair.com/Agriculture-Vision+Dataset+Terms+of+Use.pdf`. Commercial use requires a separate per-engagement agreement with Intelinair. The IP framework §4.2 row already flags this: "Research-only by default; commercial use requires a separate agreement." Per the platform's `compliance/frameworks/intellectual_property.md` §4.2 entry: "NOT YET ADOPTED. Adoption requires: (1) ADR documenting the commercial-vs-research determination; (2) per-engagement license agreement with Intelinair where commercial use is intended; (3) change-management procedure §6.3 approval per the model-version stage progression."
- **Sample size + diversity**: 21,061 RGB-NIR aerial images of US farmlands captured 2017-2019 at up to 10 cm/pixel. 9 agricultural pattern classes (cloud shadow, double plant, drydown, end row, nutrient deficiency, planter skip, storm damage, water, waterway).
- **Annotation quality**: Agronomy-expert-annotated segmentation masks. **Plant-count annotations are NOT present**. Usability for density-map regression requires adaptation: either (a) train a multi-task head that consumes the segmentation masks as auxiliary supervision while learning density-map regression from a smaller operator-labelled count subset, OR (b) treat Agriculture-Vision as pre-training data for representation learning and fine-tune on Candidate 6 operator-labelled tiles.
- **Verification status (2026-05-23)**: AWS Open Data registry confirmed at `https://registry.opendata.aws/intelinair_agriculture_vision/`. UMN affiliation cited in the IP framework §4.2 was not corroborated by the WebSearch results returned 2026-05-23 — the dataset is primarily affiliated with **Intelinair, Inc.** with collaboration from **University of Illinois Urbana-Champaign** researchers (NOT UMN per the public attribution). **Honest correction**: the IP framework §4.2 "UMN / Intelinair" framing should be refreshed to "UIUC / Intelinair" at the next IP framework cycle. (Captured in the IP framework refresh in the audit doc's thirty-fifth follow-up.)
- **Crop coverage**: US farmlands, broadly covering Midwest agriculture. Not narrowly crop-typed — the segmentation classes are agronomic-pattern-typed, not crop-typed.
- **CIPSEA / farmer-confidential implications**: Agriculture-Vision is **NOT** CIPSEA-protected — the dataset is academic-public-distributed under Intelinair's terms, not USDA NASS-submitted. Per-farm sensitivity is mitigated by Intelinair's pre-distribution processing (the dataset's published anonymisation posture); the platform should verify the per-deployment counsel review per Selection Criterion 4.
- **Supplier-relationships §4.1 alignment**: Intelinair Inc. would enter as a Category 11-adjacent supplier role (training-data source) per the supplier-relationships annual review cadence. SOC 2 / ISO 27001 attestation is the universal High-risk criterion per §4.1 step 3; Intelinair's published attestation status would be verified at the per-deployment commercial-license engagement.

#### Candidate 2 — TerraSentia derivatives (EarthSense Inc. / UIUC AIFARMS)

- **License terms (snapshot 2026-05-23)**: **No consolidated public dataset distribution**. TerraSentia is primarily a robotic-data-collection platform; commercial corpora (e.g., the Corteva engagement collecting trait data from ~200,000 maize plots over 5 years across 142 fields per the EarthSense 2025-03-21 press release) are **commercial-proprietary and not publicly redistributed**. UAV-overhead variants are author-publication-bound.
- **Sample size + diversity**: Per-publication; varies widely. The commercial corpus is large but proprietary; public derivatives are small.
- **Annotation quality**: Phenotyping-grade (sub-canopy traits + breeding-trial annotations) — high quality for the under-canopy use case. **UAV-overhead density-map annotations are rare**; TerraSentia is primarily an under-canopy robot.
- **Verification status (2026-05-23)**: EarthSense website at `https://www.earthsense.co/terrasentia` + the UIUC Center for Digital Agriculture partnership announcement (`https://digitalag.illinois.edu/2022/07/14/cda-partnership-with-earthsense/`) confirmed. **Operator must verify provenance with the academic-research lead at UIUC AIFARMS / Center for Digital Agriculture** for any specific academic subset; commercial corpus access requires direct engagement with EarthSense Inc.
- **Crop coverage**: Maize / soybean / breeding-trial focus per the published collaborations. Coverage is depth-of-canopy more than breadth-of-crop.
- **CIPSEA / farmer-confidential implications**: Per-engagement; for academic subsets the per-publication anonymisation posture applies. Commercial corpora carry breeder-confidentiality terms (Corteva's data is breeder-proprietary, not farmer-confidential per se).
- **Supplier-relationships §4.1 alignment**: EarthSense Inc. would enter as a Category 11-adjacent supplier per the annual review cadence. SOC 2 / ISO 27001 attestation per §4.1 step 3 verified at engagement.

#### Candidate 3 — GWHD — Global Wheat Head Detection

- **License terms (snapshot 2026-05-23)**: **CC-BY 4.0** — verified verbatim against the published Plant Phenomics paper at `https://spj.science.org/doi/10.34133/2020/3521852` and the arXiv pre-print at `https://arxiv.org/pdf/2005.02162` ("The dataset is released under the Attribution License (CC BY 4.0)"). **This is the cleanest license posture in the candidate roster** for plant-counting work — CC-BY 4.0 is fully permissive for commercial use with attribution.
- **Sample size + diversity**: ~6000 images at 1024×1024 px (some sources cite 4948 images); 300,000+ distinct wheat heads with bounding-box annotations; collected across **11 countries and 44 measurement sessions** — diversity is the headline feature. Available at `http://www.global-wheat.com/`.
- **Annotation quality**: Bounding-box annotations at scale. Bounding boxes require pre-processing to density-map representation — convert each bounding-box centroid to a Gaussian kernel (σ matched to the average bounding-box short-edge) and sum per tile. The adapter pattern is the IRSAD-style precedent from ADR-0001 ("scripts/adapt_irsad_to_npz.py").
- **Verification status (2026-05-23)**: All cited URLs accessible; CC-BY 4.0 license verified verbatim in the published paper.
- **Crop coverage**: **Wheat only.** This is the dominant honest limitation: GWHD does NOT cover corn / soybean / cotton / sorghum / specialty crops. For the platform's US-Midwest priority (corn V3-V8 stand counts per the model card), GWHD is a **secondary** training source — useful as pre-training / multi-crop generalisation; not a substitute for corn-specific data.
- **CIPSEA / farmer-confidential implications**: None — the dataset is internationally-collaborative academic distribution under CC-BY 4.0; no per-farm CIPSEA flow-through.
- **Supplier-relationships §4.1 alignment**: GWHD is published under an international academic collaboration (corresponding-author publication channel). The CC-BY 4.0 license is permissive enough to NOT trigger the High-risk supplier criteria; the dataset enters the supplier register as a Medium-risk research-data source. Attribution to the GWHD authors per CC-BY 4.0.

#### Candidate 4 — TasselNet / MTC / MTDC / MTC-UAV family

- **License terms (snapshot 2026-05-23)**: **Per-author terms** — for commercial use of TasselNet, interested parties should contact Prof. Zhiguo Cao (per the TasselNet GitHub README at `https://github.com/poppinace/mtc`). MTC-UAV repository at `https://github.com/Ye-Sk/MTDC-UAV` carries per-author terms. The published dataset metadata does not include an explicit MIT / Apache / CC-BY license declaration — operator must verify with the corresponding author for commercial redistribution rights.
- **Sample size + diversity**: MTC: 361 field images from 4 experimental fields across China 2010-2015. MTDC: 361 MTC-derived + bounding-box annotations. MTC-UAV: per-paper-sized UAV dataset captured via DJI Mavic 2 Pro at 12.5 m altitude at China Agricultural University.
- **Annotation quality**: Dotted-point + bounding-box annotations — appropriate format for density-map adaptation (the same Gaussian-kernel-per-centroid synthesis the platform's synthetic-v1 generator already uses).
- **Verification status (2026-05-23)**: GitHub repositories confirmed; per-author license posture documented in TasselNet README. **Operator must verify provenance with the academic-research lead at Huazhong University of Science and Technology** for the MTC family + China Agricultural University for the MTC-UAV subset.
- **Crop coverage**: **Maize tassels only.** Tasselling is V14-VT (late-vegetative / early-reproductive) — appropriate for late-season corn but NOT for V3-V8 stand-count (the model card's primary use case).
- **CIPSEA / farmer-confidential implications**: None — academic distribution.
- **Supplier-relationships §4.1 alignment**: Per-author research-data source; Medium-risk. Author-contact + commercial license terms verified at engagement.

#### Candidate 5 — Plant Phenotyping Datasets (PPD) — Aberystwyth + MSU-PID

- **License terms (snapshot 2026-05-23)**: **Per-dataset terms** at `https://www.plant-phenotyping.org/datasets-home`. Aberystwyth's National Plant Phenomics Centre publishes datasets under per-publication licenses; MSU-PID is documented in the published Machine Vision and Applications paper at `https://dl.acm.org/doi/10.1007/s00138-015-0734-6`.
- **Sample size + diversity**: Per-dataset; typically smaller-scale phenotyping research corpora.
- **Annotation quality**: Phenotyping-grade trait annotations; primarily controlled-environment imaging (fluorescence, infrared, RGB color, depth).
- **Verification status (2026-05-23)**: Plant Phenotyping Datasets website accessible; per-dataset license verified at per-dataset adoption.
- **Crop coverage**: Per-dataset; primarily research crops (Arabidopsis is heavily represented; field crops are present but less so).
- **CIPSEA / farmer-confidential implications**: None — academic distribution; controlled-environment data.
- **Supplier-relationships §4.1 alignment**: Per-publication research-data source; Medium-risk.

**Honest scope on Candidate 5**: the UAV-overhead applicability is weak. The PPD family is primarily greenhouse / growth-chamber imaging; adaptation to UAV-overhead plant counting is research-grade, not production-grade. Candidate 5 is documented for completeness; it is unlikely to be the first-adoption path.

#### Candidate 6 — Per-tenant operator-collected farmer-confidential UAV imagery + ground-truth counts

- **License terms (snapshot 2026-05-23)**: **Per-tenant proprietary**. The agriculture operator (farmer / agronomist) owns the imagery; the platform processes under the limited license per `compliance/agreements/data_processing_addendum_template.md` §4. A per-tenant DPA addendum authorises training-data use under DPA §4 ("The Platform does NOT train production models on Tenant Confidential Data without explicit written authorisation").
- **Sample size + diversity**: Per-tenant; depends on the operator's flight history + ground-truth-count collection cadence. Mid-sized US-Midwest agriculture operator estimate: 5000 acres × 2 UAV flights/season × 3 seasons × ~50 tiles/100 acres = order of **15,000-30,000 labelled UAV tiles if ground-truth stand counts are collected at the same density**. The ground-truth count is the rate-limiting factor — UAV imagery scales easily; per-tile point annotations are labour-intensive.
- **Annotation quality**: Operator-supplied; varies widely. Best case: per-tile point annotations from a hand-count survey. Worst case: per-row counts from an operator's notebook (requires interpolation to per-tile density maps).
- **Verification status (2026-05-23)**: Per-tenant; verification is the per-tenant DPA addendum process.
- **Crop coverage**: Per-tenant; the platform's US-Midwest priority points to corn / soybean as the most likely first Candidate 6 adoption.
- **CIPSEA / farmer-confidential implications**: **High**. Every per-farm tile is `farmer_confidential` by default per the platform's `_VALID_DATA_CLASSIFICATIONS`. CIPSEA flow-through fires if the platform ever submits to USDA NASS (the platform does NOT — per `ml/cards/agriculture/plant_counter.md` "Compliance / privacy note"); commercial-sensitivity flow-through fires per the per-tenant DPA. **The trained model itself becomes a derivative work whose distribution may be restricted to the originating operator's scope** (per the farmer's confidentiality posture).
- **Supplier-relationships §4.1 alignment**: The operator-tenant is **not** a supplier — the tenant is the data-controller in DPA terms. The supplier-relationships framework applies if the operator uses a sub-processor (e.g., a third-party agronomy-records system that holds the stand-count data) — that sub-processor would need to be onboarded per §4.1 universal High-risk criteria + the mutual NDA template Section 2 recital 1.

#### Candidate 7 — Continued synthetic-data augmentation with field-condition domain randomisation

- **License terms**: **Platform-owner copyright** (same as the existing ADR-0003 generator).
- **Sample size + diversity**: Scales arbitrarily. Domain-randomisation overlay would expand the per-tile feature distribution to cover: lighting variation (per-tile irradiance scaling), soil-texture heterogeneity (per-tile soil-class noise), row geometry (per-tile 20" / 30" / 36" row spacing synthesis), weed interference (random weed-shaped distractors at low density), lodging shadows (per-plant shadow-direction modelling).
- **Annotation quality**: Synthetic — by construction, the ground-truth target is the generator's input.
- **Verification status**: Self-verifying via the generator's MANIFEST.json + the existing per-tile invariant.
- **CIPSEA / farmer-confidential implications**: None — platform-owner-copyright.
- **Supplier-relationships §4.1 alignment**: No supplier — in-repo.

**Honest scope on Candidate 7**: this is **not a true real-data path**. The head cannot advance past `-candidate` regardless of synthetic-corpus scale, because the cv-ml hard rule is unambiguous about the held-out-site-from-different-site requirement. Candidate 7 is documented here as the **default fallback** for as long as Candidates 1-6 fail to land — the model stays at `-candidate`, and the synthetic corpus continues to be the training source, but the operator + cv-ml lead know that this is the placeholder posture, not the destination.

### Selection criteria

A candidate dataset must satisfy **all** of the following to be selected:

| # | Criterion | Threshold | Owner |
|---|---|---|---|
| 1 | **Minimum sample size** | ≥ 1000 labelled UAV tiles with plant count or density annotations (corresponding to the synthetic-v1's 1000-tile total scale; per-deployment validation set requires an additional held-out corpus of comparable size) | cv-ml |
| 2 | **Annotation completeness** | Point-annotations OR density maps preferred; bounding boxes acceptable but require pre-processing to density-map representation (Gaussian-kernel-per-centroid synthesis matching the ADR-0003 generator pattern) | cv-ml |
| 3 | **License compatibility** | License explicit on publication-host landing page or vendor agreement; permissive enough for the platform's BSD-permissive code license (CC-BY 4.0, MIT, Apache 2.0, U.S. public domain all qualify; LGPL-flavoured data licenses are acceptable per the platform's `simplekml` precedent in `compliance/frameworks/intellectual_property.md` §3.3; **research-only-by-default licenses (Agriculture-Vision per Intelinair's terms; TasselNet per-author terms; per-publication academic licenses) are NOT compatible with commercial deployment without a separate per-engagement agreement** — honest flag per the IP framework §4.2 "Pending — production data plan" row) | compliance |
| 4 | **CIPSEA / farmer-confidential pathway documented** | Per-deployment: either (a) the dataset is publicly distributed + agronomy-expert-anonymised (Candidates 1, 3, 4, 5 where license allows); OR (b) per-tenant DPA addendum executes (Candidate 6) with explicit training-data authorisation language + `farmer_confidential` flow-through + per-tenant destruction-certificate language; OR (c) the per-publication anonymisation posture is verified at adoption (Candidate 2 academic subsets) | compliance + per-tenant counsel |
| 5 | **Vendor SOC 2 / ISO 27001 attestation** (where applicable) | For commercial vendors only (Candidate 1 Intelinair commercial license; Candidate 2 EarthSense commercial corpus): SOC 2 Type II OR ISO/IEC 27001 (2013 or 2022) attestation within 12 months of issuance per `compliance/frameworks/supplier_relationships.md` §4.1 step 3 universal High-risk criterion. Academic + public-domain + CC-BY candidates exempt. | operator IT lead |
| 6 | **Crop coverage match** | US Midwest priority: corn V3-V8 + soybean V2-V4 are the highest-priority slices per the model card; cotton + sorghum + wheat are secondary. Candidates whose crop coverage is wheat-only (GWHD) or maize-tassel-only (TasselNet family) are documented as **secondary / augmentation** training sources, NOT primary | cv-ml |
| 7 | **Held-out-site validation set** | The training corpus AND a held-out validation corpus from a **different** geographic region — per the cv-ml hard rule + the model card "Eval data" section: "Held-out site protocol: train on Florida, test on Indiana (or any geographically disjoint set)." Validation set may come from a different Candidate than training. | cv-ml |
| 8 | **Cost cap** | First-year adoption cost ≤ **USD 50,000** as a rough order of magnitude (operator IT lead approves above this floor; platform owner approves above USD 100,000) | platform owner + operator IT lead |

### First-adoption analysis — which candidate is the most realistic first path

**Most realistic: Candidate 3 (GWHD — Global Wheat Head Detection) as cleanest first adoption, paired with Candidate 6 (per-tenant operator-collected) as the deployment-specific corpus that unlocks corn / soybean coverage.**

Reasoning:

- **License clarity**: GWHD is **the only candidate in the roster with an explicit CC-BY 4.0 license posture** verified verbatim against the published paper. This eliminates the dominant blocker (license uncertainty) that constrains Candidates 1, 2, 4, 5.
- **Sample size**: GWHD's ~6000 images comfortably exceed Criterion 1's 1000-tile threshold.
- **Annotation completeness**: GWHD's bounding-box annotations adapt cleanly to density-map representation via Gaussian-kernel-per-centroid synthesis — the same pattern the synthetic-v1 generator already uses.
- **CIPSEA compliance**: GWHD is international academic distribution; CIPSEA flow-through is N/A.
- **Held-out-site validation**: GWHD's 11-country diversity supports geographic held-out splits natively.
- **Cost**: GWHD adoption is no-cost (CC-BY 4.0 + free download).

**The honest caveat**: GWHD covers **wheat only**. For the platform's US-Midwest priority (corn / soybean), GWHD is the **first adoption** for license-discipline + pipeline-validation purposes, NOT the first adoption for crop-coverage purposes. The platform's intended-use crop coverage requires Candidate 6 (per-tenant operator-collected corn / soybean imagery) for primary stand-count work.

**Therefore the expected adoption path is two-stage**:

1. **First adoption**: GWHD (Candidate 3) as the pipeline-validation real-data corpus. This advances the head from synthetic-only `-candidate` to a real-data-trained `-candidate` (the IRSAD precedent: `hotspot_unet-0.2.0-candidate` per ADR-0001 followed the same pattern) and demonstrates the loader + pre-processing + held-out-site validation harness composes end-to-end against a real corpus.
2. **Second adoption**: Candidate 6 (per-tenant operator-collected) for the crop-coverage-correct corpus. This advances the head toward `-shadow` for the originating operator's deployment scope.

**Candidate 1 (Agriculture-Vision)** is the second-most-realistic broad academic candidate — but only after Intelinair counter-signs a commercial-use grant OR the platform restricts adoption to "research" workflows under Intelinair's terms. The license-engagement work is the dominant constraint.

**Candidates 2, 4, 5** are augmentation paths after the first-adoption corpus lands.

**Candidate 7** is the fallback if Candidates 1-6 fail to land.

---

## Consequences

### Positive

- **Decision framework is documented**, not waiting on the adoption moment. When access lands, the operator IT lead + cv-ml lead can run the selection-criteria checklist + cite this ADR rather than re-deriving the framework.
- **Honest license + provenance posture** for every enumerated candidate — no fabricated dataset names; every URL + license + access mechanism is the 2026-05-23 snapshot operator must re-verify at adoption.
- **Honest correction to the IP framework §4.2 attribution** — Agriculture-Vision is UIUC / Intelinair per the 2026-05-23 WebSearch results (NOT UMN as the IP framework currently records); this ADR captures the correction + the IP framework refresh in the audit-doc's thirty-fifth follow-up reflects it.
- **Two-stage adoption path** (GWHD first for license discipline + pipeline validation; Candidate 6 second for crop-coverage correctness) is documented as the expected workflow — operators reading this ADR understand the first-adoption decision is GWHD, not the broadest dataset.
- **Candidate 7 fallback** is honest: the synthetic-data ceiling is reaffirmed, and the operator + cv-ml lead know that staying at `-candidate` is the explicit posture as long as Candidates 1-6 fail to land.

### Negative

- **No selection is made.** Operators reading this ADR get a framework, not an adopted dataset. Adoption requires a follow-up ADR (per-dataset, per-tenant where farmer-sourced) once access lands.
- **GWHD's wheat-only coverage** means the first-adoption corpus does NOT cover the US-Midwest corn / soybean priority. The two-stage adoption path is more realistic than a single-adoption shortcut, but it requires the platform to ship a `-candidate` model trained on wheat-only data and validated on a held-out wheat split — the corn / soybean coverage only lands at second-adoption.
- **Candidate enumeration is non-exhaustive.** New academic datasets land regularly (the Extended Agriculture-Vision dataset published at arXiv 2303.02460 is one example identified via WebSearch but not enumerated above because it inherits Agriculture-Vision's research-only-by-default license posture). The candidate roster will need refresh per the supplier-relationships annual review cadence.
- **License verification snapshot ages.** Per the equivalent point in ADR-0004: a dataset that was CC-BY 4.0 on 2026-05-23 may shift terms; re-verification at adoption is mandatory.

### Out of scope (for this ADR; explicit follow-ups)

- **Per-dataset adoption decisions.** A separate follow-up ADR per adopted dataset lands the actual selection + vendor onboarding + DPA amendment + IP framework §4.2 row refresh.
- **Per-tenant deployment-scope contracts.** Candidate 6 adoption requires a per-tenant DPA addendum.
- **Active-learning / label-correction passes** on real-data labels. Per the IRSAD weak-label precedent in ADR-0001, real datasets may carry their own label-noise patterns that the platform should document at adoption.
- **Cross-tenant model aggregation.** Per DPA §4 + cv-ml hard rule + working agreement #2, the platform does NOT aggregate per-tenant models across operator-tenants without affirmative per-tenant authorisation. Cross-tenant aggregation is permanently out of scope absent explicit consent.
- **Adaptive Gaussian-kernel σ.** Per the ADR-0003 "Out of scope" section: adaptive σ scaled to inter-plant distance is the standard improvement for the real-data case; not wired here.

---

## Alternatives considered

### Alternative A — Do not adopt any real data; stay at `-candidate` permanently

Rejected. The model card's intended-use commits the head to stand-establishment scouting + variable-rate replant prescription generation + USDA NASS-style population reporting for the operator's records. The publishability gate refuses scaffold / candidate records for customer-facing deliverables. Staying at `-candidate` permanently means the platform never ships the plant counter — which violates `CLAUDE.md`'s agriculture value proposition.

### Alternative B — Start with Agriculture-Vision under research-only terms

Considered, partially rejected as the **first** adoption. Agriculture-Vision is the highest-volume publicly-available agriculture dataset, but its **research-only-by-default license** is the dominant blocker. Adopting Agriculture-Vision for "research" workflows requires operator + tenant + counsel to agree on what counts as research under Intelinair's terms — a per-engagement determination that is slower than GWHD's CC-BY 4.0 path. Agriculture-Vision is a **second-stage** candidate after a commercial-use grant lands OR research-workflow scope is bounded.

### Alternative C — Start with Candidate 6 per-tenant operator-collected directly

Considered, partially rejected as the **first** adoption. Candidate 6 is the crop-coverage-correct path but is per-tenant proprietary — the trained model is per-tenant, not cross-tenant. Starting with Candidate 6 directly forces every deployment to wait for the first per-tenant DPA addendum to execute before any real-data training run is possible. Starting with GWHD first lets the platform validate the loader + pre-processing + held-out-site harness against a real corpus before the per-tenant DPA dance begins.

### Alternative D — Build a synthetic-real hybrid pipeline now

Considered, partially adopted as Candidate 7. Documented here as the fallback; the head stays at `-candidate` regardless. A hybrid pipeline (synthetic pretrain → real-data fine-tune, per the IRSAD two-stage pattern documented in ADR-0001's "Out of scope" section) is a sensible engineering choice **once** real data lands — but is not a substitute for the real-data adoption itself.

---

## Verification

- **Candidate dataset URLs (verified 2026-05-23 via WebSearch)**:
  - Agriculture-Vision Terms of Use: `https://agriculture-vision.intelinair.com/Agriculture-Vision+Dataset+Terms+of+Use.pdf`.
  - Agriculture-Vision AWS Open Data registry: `https://registry.opendata.aws/intelinair_agriculture_vision/`.
  - Extended Agriculture-Vision pre-print: `https://arxiv.org/pdf/2303.02460`.
  - TerraSentia EarthSense: `https://www.earthsense.co/terrasentia`.
  - UIUC Center for Digital Agriculture partnership: `https://digitalag.illinois.edu/2022/07/14/cda-partnership-with-earthsense/`.
  - GWHD paper (Plant Phenomics): `https://spj.science.org/doi/10.34133/2020/3521852`.
  - GWHD arXiv pre-print: `https://arxiv.org/pdf/2005.02162`.
  - GWHD dataset portal: `http://www.global-wheat.com/`.
  - TasselNet GitHub: `https://github.com/poppinace/mtc`.
  - MTDC-UAV GitHub: `https://github.com/Ye-Sk/MTDC-UAV`.
  - TasselNet PubMed: `https://pubmed.ncbi.nlm.nih.gov/29118821/`.
  - Plant Phenotyping Datasets portal: `https://www.plant-phenotyping.org/datasets-home`.
  - MSU-PID paper (ACM): `https://dl.acm.org/doi/10.1007/s00138-015-0734-6`.
- **License terms snapshot age**: 2026-05-23. Re-verification required at adoption per Selection Criterion 3.
- **Honest correction**: Agriculture-Vision is UIUC / Intelinair affiliated per 2026-05-23 WebSearch (NOT UMN as the IP framework §4.2 row currently records). The IP framework refresh in the audit-doc's thirty-fifth follow-up captures this correction. **Operator must verify provenance with the academic-research lead at UIUC** (the publication corresponding-author channel) for any Agriculture-Vision adoption.
- **Selection-criteria threshold cross-references**:
  - Criterion 2 annotation completeness cross-references `PlantCounter.forward` shape contract at `ml/inference/agriculture/models/plant_counter.py` + the Gaussian-kernel-per-centroid pattern at `scripts/generate_agriculture_plant_counter_synthetic_dataset.py`.
  - Criterion 5 SOC 2 / ISO 27001 attestation cross-references `compliance/frameworks/supplier_relationships.md` §4.1 step 3.
  - Criterion 6 crop coverage cross-references the model card's "Eval data" slice table (corn V3-V5 / V6-V8; soybean V2-V4; 30" / 20" row corn).
  - Criterion 7 held-out-site cross-references the cv-ml agent hard rule + the model card "Eval data" Florida-to-Indiana protocol example.
- **Integration plan trace**:
  - Step 1: per-dataset ADR amendment (e.g., ADR-0006 for GWHD; ADR-0007 for Candidate 6).
  - Step 2: operator IT lead onboards per supplier-relationships §4.1.
  - Step 3: per-tenant DPA addendum (Candidate 6 only).
  - Step 4: generate `ml/training/agriculture/data/plant_counter_real_v1/` matching the ADR-0003 `.npz` format (same `input` shape + `density` shape + `plant_count_gt` int64 so the existing loader composes unchanged).
  - Step 5: train + emit `plant_counter-0.2.0-candidate` (real-data-trained; still `-candidate` pending held-out-site validation).
  - Step 6: held-out-site validation per the model card "Eval data" section → `-shadow` advancement.
  - Step 7: operator IT lead approves + emits `change.merged` with `change_category = "model_version"` per the change-management procedure.

---

## Cross-references

- Companion format ADR: `docs/adr/ADR-0003-agriculture-plant-counter-dataset-format.md` (the format decision this ADR builds on; same `.npz` per-tile layout + same Gaussian-kernel density-map ground-truth pattern).
- Solar real-data precedent ADR: `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md` (IRSAD MIT-licensed adoption; the precedent for license + provenance + adapter discipline; the two-stage `0.1.0-candidate → 0.2.0-candidate` versioning pattern this ADR's integration plan inherits).
- Sibling substation ADR: `docs/adr/ADR-0004-substation-thermal-anomaly-real-data-adoption.md` (same framework structure for the substation domain).
- Model card: `ml/cards/agriculture/plant_counter.md` — "Real-data candidates (future, under license review)" section cross-references this ADR.
- Inference head: `ml/inference/agriculture/models/plant_counter.py` (the consumer of the trained head's predictions; density-map integration over per-row or whole-tile geometry to emit `plant_count`).
- Training scaffold: `ml/training/agriculture/plant_counter_train.py` (the loader + training loop the adopted dataset plugs into).
- IP framework: `compliance/frameworks/intellectual_property.md` §4.2 (the training-data IP row to be refreshed at per-dataset adoption; the Agriculture-Vision "UMN / Intelinair" attribution requires the UIUC correction at the next refresh).
- Supplier-relationships framework: `compliance/frameworks/supplier_relationships.md` §4.1 (universal High-risk supplier onboarding criteria; SOC 2 / ISO 27001 + NDA contract terms); §2 master table (a 16th category — "Training-data sources" — is implicit in this ADR's framing and the supplier-relationships annual review may make it explicit per the framework's Section 7.4 review-cadence triggers).
- Independent security review roadmap: `compliance/frameworks/independent_security_review_roadmap.md` §2 (SOC 2 Type II + ISO 27001 expectations for vendor data); the platform's own posture is "documented intent" (0/6 dimensions completed) — vendor attestations are required even though the platform itself does not yet hold them.
- DPA template: `compliance/agreements/data_processing_addendum_template.md` §4 (no training on Tenant Confidential Data without explicit authorisation); §10 (cloud sub-services where Candidate 1 Intelinair commercial license or Candidate 2 EarthSense commercial corpus apply); §11 (DLP egress).
- NDA template: `compliance/agreements/non_disclosure_agreement_template.md` Section 2 recital 1 (sub-processor onboarding engagement form — the contract anchor for Candidate 6 operator-tenant's sub-processor sub-relationships).
- Jurisdiction reference: `compliance/jurisdictions/us_federal.md` — "Privacy / data — federal" section (CIPSEA / 7 U.S.C. § 2276 + USDA NASS handling; per-farm sensitivity flow-through for Candidate 6 operator-collected imagery).
- Change management procedure: `compliance/runbooks/change_management_procedure.md` §8.3 (the `change.merged` audit event with `change_category = "model_version"` that fires at integration plan Step 7 — no new audit event type per the brief's hard constraint).
- Audit-doc follow-up: `docs/compliance/regulatory-threshold-audit-2026-05-22.md` thirty-fifth follow-up (the documentation pass that landed this ADR + the sibling ADR-0004).
