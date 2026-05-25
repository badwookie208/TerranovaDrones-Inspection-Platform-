# ADR-0009: Methane `hyperspectral_plume_detector` first-real-data adoption — Stanford 2024-2025 Large-Scale Controlled Methane Releases (CC-BY 4.0)

- **Status**: **WITHDRAWN 2026-05-25** — adoption-time file-structure inspection found that the Stanford 2024-2025 dataset is **ground-truth ONLY** (7,125 files / 2.61 GB: gas-flow CSVs + meteorological CSVs + sky-camera images + per-event metadata; ZERO satellite scene files). The 12 satellite instruments encoded in filename suffixes (`_EN`, `_GH5`, `_S2C`, `_WV`, etc.) refer to OVERPASSES whose imagery is NOT redistributed by Stanford — operators must obtain satellite imagery separately. The "Stanford-as-Stage-1-training-corpus" plan in this ADR is therefore structurally infeasible. See the 52nd audit-doc follow-up for the finding + the platform's discipline ("re-verification at adoption is mandatory") + the deferred re-selection path. ADR-0010 (architecture decision) remains valid — the per-pixel CNN architecture is dataset-agnostic and applies to any future Stage 1 selection.
- **Original Status**: Proposed
- **Date**: 2026-05-25
- **Domain**: Oil & gas (methane) — `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py` + `ml/cards/oil_gas/methane/hyperspectral_plume_detector.md`. **NO existing trainer at `ml/training/oil_gas/methane/` for the hyperspectral modality** — this ADR commits to authoring one as part of the adoption workstream.
- **Decision-makers**: Platform owner; cv-ml agent (training pipeline + first neural head architecture); thermography agent (hyperspectral retrieval anchor); compliance agent (License + Authorisation Trail row + EPA OOOOa/OOOOb evidence-of-record flow-through); operator IT lead (per-deployment supplier-relationships §4.1 onboarding).

## Honest scope statement — read first

This ADR lands **Stage 1 first-real-data adoption** for the methane `hyperspectral_plume_detector` head **ONLY**. The two sibling methane heads (`ogi_plume_unet`, `tdlas_plume_detector`) stay at their current stages per ADR-0008's first-adoption analysis — `ogi_plume_unet` Stage 1 advancement remains gated on GasVid author-contact license verification OR per-tenant Candidate 6 onboarding; `tdlas_plume_detector` is structurally blocked (no public-corpus path).

**This ADR's adoption workstream is MATERIALLY LARGER than ADR-0006 (GWHD) and ADR-0007 (HF AndrzejDD).** Per the cv-ml readiness assessment in ADR-0008, the `hyperspectral_plume_detector` head is currently rule-based (`median + MAD` z-score thresholding on a column-density map; NO learned parameters; `from_pretrained()` raises). Advancing it requires **architecting + training a first neural model** rather than "swap the dataset and re-train an existing CNN" (the substation `component_classifier` and agriculture `plant_counter` adoption pattern). This is a **multi-day workstream, NOT a same-day adoption** — adopters reading this ADR should NOT expect a `hyperspectral_plume_detector-0.2.0-candidate.pt` artifact on disk same-day from ADR-0009 landing.

The first-neural-architecture design itself may merit its own ADR (a future ADR-00xx, "ADR-0009 sibling: hyperspectral plume detection architecture") OR may be folded into the adoption workstream's audit-doc follow-up depending on how much architectural debate the design generates. ADR-0009 here is the **dataset SELECTION**; the architecture is the **adoption workstream's open question**.

This ADR is **the methane analogue of ADR-0006 (GWHD agriculture) and ADR-0007 (HF AndrzejDD substation)** — same shape: one publicly-licensed corpus advances one head from synthetic / rule-based to real-data `-candidate`, with explicit honest-scope caveats about partial coverage and held-out-site validation gating `-shadow` advancement.

The selection IS made here. The adoption workstream is a separate (larger) follow-up that lands `hyperspectral_plume_detector-0.2.0-candidate.pt`.

## Context

### Current state

`hyperspectral_plume_detector-0.1.0-scaffold` is rule-based per `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py::HyperspectralPlumeDetector`. The body computes `robust_z = (col_density - median) / (MAD * 1.4826)` on a 2-D column-density input map, thresholds at `HYPERSPECTRAL_Z_THRESHOLD` (default 3.0 σ), filters to connected components ≥ `HYPERSPECTRAL_MIN_PIXELS` (default 10 px), emits one `MethaneDetection` per connected component. No learned parameters. `from_pretrained()` raises `NotImplementedError` because there ARE no weights — this is by design for a scaffold.

The model card honestly documents the scaffold's known failure modes: **water-vapour cross-talk** (3.2-3.4 µm absorption bands overlap H₂O), **dark-target retrieval noise**, **BRDF-induced apparent column density on slanted surfaces**. These are the failure modes a first neural model would need to learn to discriminate against — the rule-based z-score doesn't try.

The cv-ml hard rule is unambiguous: **"Never deploy a model without a held-out test set from a *different* site than training data."** The `-scaffold` ceiling is the rule's operational expression for the hyperspectral head — there's no test set at all today, let alone held-out-site.

### Why a Stage 1 selection is possible now

ADR-0008 (methane real-data adoption framework, 2026-05-25) enumerated 7 candidates + selection criteria + first-adoption analysis but deferred per-head Stage 1 selections to follow-up ADRs (analogue of ADR-0006/0007). The 2026-05-25 multi-agent research pass surfaced two findings that enable a Stage 1 selection for the hyperspectral head specifically:

1. **Two hyperspectral candidates have explicit permissive licenses verbatim-verified on host pages**:
   - **Candidate 1 (Stanford 2024-2025 Controlled Methane Releases)** — `https://purl.stanford.edu/qh001qt3946` carries the verbatim license string "Creative Commons Attribution 4.0 International license (CC BY)". Re-verified 2026-05-25 at 19:58 UTC: license string still present + page accessible.
   - **Candidate 2 (NASA EMIT L2B Estimated Methane Plume Complexes V002)** — DOI `10.5067/EMIT/EMITL2BCH4PLM.002` carries the verbatim license string "openly shared, without restriction, in accordance with the EOSDIS Data Use and Citation Guidance".

2. **The OGI head's Stage 1 path (Candidate 7 GasVid) remains blocked** on author-contact license verification per ADR-0008 first-adoption analysis. The TDLAS head's Stage 1 path is structurally blocked (no public corpus identified). The hyperspectral head is therefore the ONLY methane head with a clean Stage 1 public-corpus path TODAY.

The choice between Candidate 1 and Candidate 2 is informed by:

| Dimension | Candidate 1 (Stanford 2024-2025) | Candidate 2 (NASA EMIT V002) |
|---|---|---|
| License | CC-BY 4.0 explicit on host page | EOSDIS "openly shared, without restriction" |
| Scope | Hundreds of controlled releases at 2 Western US sites 2024-2025 | Global, operational, no controlled-release ground truth |
| Ground truth | Per-release gas flow rate (1s resolution) + meteorological context (5s wind, temp, humidity, soil moisture, cloud cover, solar irradiance) | Per-plume-complex ppm·m + uncertainty (algorithmic retrieval) |
| 12 satellite instruments overpassed | Mix of government, non-profit, private; purpose-built or repurposed for methane | EMIT (ISS imaging spectrometer) only |
| Suitability for training | EXCELLENT — known ground truth per release event enables supervised learning of `(retrieved_column_density, ground_truth_mass_flux)` | Suitable for held-out evaluation but ground truth is the retrieval itself (no independent flow-rate calibration) |
| Suitability for held-out evaluation | LIMITED — single-controlled-release-system scope from 2 sites | EXCELLENT — global operational diversity |

**Combined**: Candidate 1 trains; Candidate 2 validates. This is the multi-corpus split the cv-ml hard rule expects when a single corpus doesn't naturally span "different sites".

### Why `hyperspectral_plume_detector` specifically (and not OGI or TDLAS)

Per the cv-ml readiness assessment in ADR-0008:

| Head | Current stage | Stage 1 public-data path TODAY | Status |
|---|---|---|---|
| `ogi_plume_unet` | `0.1.0-candidate` (synthetic) | Candidate 7 GasVid (DEFER pending author-contact) OR Candidate 6 per-tenant LDAR | **BLOCKED** on procedural license verification or tenant onboarding |
| **`hyperspectral_plume_detector`** | **`0.1.0-scaffold`** (rule-based) | **Candidate 1 Stanford CC-BY 4.0 + Candidate 2 EMIT held-out** | **AVAILABLE — this ADR** |
| `tdlas_plume_detector` | `0.1.0-scaffold` (rule-based) | Candidate 6 per-tenant LDAR ONLY (no public corpus) | **STRUCTURALLY BLOCKED** |

This pattern is **fully analogous to GWHD/ADR-0006** for the agriculture domain and **HuggingFace AndrzejDD/ADR-0007** for the substation domain: one head moves to real-data `-candidate`, sibling heads stay honest-scope deferred.

The architectural-lift asymmetry vs ADR-0006/0007 is acknowledged in the "Honest scope" section above and re-stated in "Consequences — Negative" below.

---

## Decision

**The platform adopts the Stanford 2024-2025 Large-Scale Controlled Methane Releases dataset (CC-BY 4.0) as the Stage 1 first-real-data corpus for the methane `hyperspectral_plume_detector` head, paired with NASA EMIT L2B V002 as the held-out-site validation corpus per cv-ml Criterion 7.**

- **Selected training corpus**: Reuland, F., Adams, T., Kort, E. A., and Brandt, A. R. (2025). *Large-Scale Controlled Methane Releases for Satellite-Based Detection and Emission Quantification of Methane Point-Sources*. Version 5. Stanford Digital Repository. `https://purl.stanford.edu/qh001qt3946`. DOI `10.25740/qh001qt3946`.
- **License**: Creative Commons Attribution 4.0 International (SPDX `CC-BY-4.0`) — verbatim verified on host page 2026-05-25.
- **Selected held-out validation corpus**: NASA EMIT L2B Estimated Methane Plume Complexes V002. DOI `10.5067/EMIT/EMITL2BCH4PLM.002`. License: "openly shared, without restriction, in accordance with the EOSDIS Data Use and Citation Guidance" (verbatim, 2026-05-25). V001 is decommissioned (2026-03-26) — use V002 only.

**Promotion outcome (target)**: `MODEL_VERSION_REGISTRY["hyperspectral"]` bumps from `0.1.0-scaffold` (rule-based) to `0.2.0-candidate` (first neural model, real-data-trained on Stanford + held-out-validated on EMIT V002). **Stays at `-candidate`**, NOT `-shadow`, per the cv-ml hard rule — even though the held-out corpus is from a DIFFERENT site than training, it is NOT a customer site. `-shadow` advancement remains gated on per-tenant Candidate 6 operator LDAR validation OR a published held-out-customer-site benchmark.

### Why Stanford 2024-2025 + EMIT V002 over the alternatives

- **Stanford 2024-2025 (Candidate 1) over AVIRIS-NG IS-GEO (Candidate 3)**: AVIRIS-NG IS-GEO has Caltech/JPL copyright + likely permissive distribution but the license string is NOT verbatim-extractable from the JPL landing page on 2026-05-25 — fails Selection Criterion 3. Stanford's CC-BY 4.0 is verbatim-verifiable today. Re-verification discipline (ADR-0007 §192 precedent) forbids adopting a candidate without a clean license check at adoption time.
- **Stanford 2024-2025 (Candidate 1) over MethaneMapper MHS (Candidate 4)**: MethaneMapper has the largest single hyperspectral methane corpus (1,200+ AVIRIS-NG flight lines) but its license is "UCSB license" referenced from the README without LICENSE-file verification on 2026-05-25 — fails Criterion 3 today. MAY be adopted later as supplementary training data if the LICENSE file clears verification.
- **Stanford 2024-2025 (Candidate 1) over Carbon Mapper (Candidate 5)**: Carbon Mapper is Modified CC BY-SA non-commercial-by-default — incompatible with commercial-platform posture per Criterion 3 + ADR-0005 Agriculture-Vision rejection precedent.
- **EMIT V002 (Candidate 2) over AVIRIS-NG California (sub-candidate)**: EMIT has explicit "openly shared, without restriction" license text + global operational diversity matches Criterion 7 "different site than training" requirement.
- **Single Stanford corpus VS multi-corpus training (Stanford + MethaneMapper or Stanford + AVIRIS-NG)**: defer multi-corpus training to a future re-verification cycle. Stanford alone meets Selection Criterion 1 (≥ 100 scenes covering ≥ 3 emission scales) and is the cleanest license posture; multi-corpus expansion is incremental improvement, not blocking for Stage 1.

### Integration plan

The adoption workstream follows the GWHD/ADR-0006 + HF AndrzejDD/ADR-0007 pattern, with an **additional architecture-design step** that wasn't required for those substation/agriculture adoptions:

1. **Operator IT lead** onboards Stanford Digital Repository as a Category 11-adjacent **Training-data source (academic / institutional repository)** supplier per `compliance/frameworks/supplier_relationships.md` §4.1. Stanford is a recognised research institution; CC-BY 4.0 license + Stanford SOC 2 / ISO 27001 attestation (verified at onboarding moment) satisfy §4.1 step 3 universal High-risk criteria. The supplier register row is created with `risk_level = "Low"` (permissive license + institutional publisher + no per-record PII).
2. **Compliance agent** populates the `intellectual_property.md` §4.2 row for the dataset adoption: `License = CC-BY-4.0`, `Authorisation Trail = Stanford Digital Repository landing-page verification + CC-BY 4.0 §3(a)(1) attribution string preserved`, `Attribution = "Reuland, F., Adams, T., Kort, E. A., and Brandt, A. R. (2025). Large-Scale Controlled Methane Releases..."` (verbatim citation).
3. **Operator** downloads the corpus to `_external/stanford_hyperspectral_methane_2024_2025/` (gitignored per existing pattern; CC-BY 4.0 attribution string preserved alongside in a `NOTICE` file). Spot-check the per-release files for: file format (cocina metadata indicates "Mixed Materials" = Data + Image + Text — likely CSV / NetCDF / GeoTIFF), per-release temporal alignment with satellite overpass timestamps, gas-flow rate units (kg/h preferred; convert from g/s or lb/h if needed).
4. **cv-ml agent + thermography agent** co-author the **first neural architecture decision** (this is the workstream-specific open question per ADR-0008's "bigger architectural lift" finding). Candidate architectures:
   - **(a) Small per-pixel CNN** (3-5 layers, e.g. similar to `ComponentClassifier`'s shape) consuming retrieved-column-density tiles and emitting per-pixel plume probability. Lowest architectural risk; familiar pattern.
   - **(b) Hyperspectral-aware Transformer** (à la MethaneMapper UCSB) consuming raw radiance cubes; learns retrieval + classification jointly. Highest architectural risk; biggest potential lift.
   - **(c) Learned-threshold-over-retrieval** (a thin learned head over the existing rule-based z-score output — effectively a "tune the threshold per scene" model). Lowest architectural risk; minimal lift over the scaffold.
   - **The architecture decision is OUT OF SCOPE for this ADR**; the adoption workstream's first task is to make the decision and document it (either as a sibling ADR or as an audit-doc-follow-up architecture section).
5. **cv-ml agent** authors `scripts/adapt_stanford_hyperspectral_methane_to_npz.py`:
   - Loads the corpus from `_external/stanford_hyperspectral_methane_2024_2025/`.
   - Per release event: extracts the satellite scene matching the release window + co-registers retrieval product + builds per-pixel plume mask from release-coordinate + wind + diffusion model (the model card's "Pending — production data plan" section flags this as the open mask-generation question; the adoption workstream may need additional inputs from the dataset's meteorological time-series).
   - Emits per-scene `.npz` files at `ml/training/oil_gas/methane/data/hyperspectral_stanford_v1/{train,val}/` with: `column_density` (float32 H×W ppm·m), `mask` (uint8 H×W binary plume mask), `meta` (dict carrying satellite_instrument + overpass_utc + ground_truth_kg_per_hr).
   - Writes `MANIFEST.json` with per-corpus provenance (source URL, license string verbatim, DOI, dataset version Version 5, retrieval datetime), per-split scene counts, per-instrument scene counts, per-emission-rate-tier counts, **CC-BY 4.0 attribution string verbatim**.
6. **cv-ml agent** authors `scripts/train_methane_hyperspectral_stanford.py`:
   - Composes against the new `hyperspectral_stanford_v1` dataset directory.
   - Trains the chosen neural architecture (step 4 decision).
   - Uses the same promotion-rule pattern as ADR-0006 + ADR-0007: write `hyperspectral_plume_detector-0.2.0-candidate.pt` ONLY if best-epoch F1 / IoU / per-pixel AUC (whichever the architecture supports) exceeds a documented baseline (TBD: comparison against the existing rule-based scaffold's z-score predictions on the same val split is the natural baseline).
   - Held-out evaluation against EMIT V002 (Candidate 2) is a SEPARATE eval pass after promotion — the EMIT pass tests cross-instrument generalisation, NOT the rule-based-vs-neural lift.
7. **Registry bump**: `ml/inference/oil_gas/methane/_version.py` updates `("hyperspectral_plume_detector", "0.1.0", "scaffold")` → `("hyperspectral_plume_detector", "0.2.0", "candidate")`. The `HyperspectralPlumeDetector.from_pretrained()` updates to load the new candidate weights (raising `NotImplementedError` is no longer the right contract once the head has weights).
8. **Audit-doc follow-up** appended to `docs/compliance/regulatory-threshold-audit-2026-05-22.md` documenting the actual training run + verbatim CC-BY 4.0 attribution + honest-scope caveats. Same discipline as ADR-0007's 48th follow-up.

---

## Consequences

### Positive

- **Methane domain moves off the synthetic / rule-based ceiling.** First methane head to reach real-data `-candidate` stage. Substation + agriculture + methane domains now each have ONE head at real-data — the platform's "first head per domain" milestone advances from 2/4 to 3/4 (solar via ADR-0001/IRSAD; agriculture via ADR-0006/GWHD; substation via ADR-0007/HF AndrzejDD; methane via ADR-0009/Stanford).
- **Stage 1 selection is HONEST about scope.** The other two methane heads (`ogi_plume_unet`, `tdlas_plume_detector`) stay deferred per ADR-0008's explicit deferral analysis. No claim of "methane domain advanced" — only the hyperspectral head moves.
- **License posture is operationally cleanest in the methane roster.** CC-BY 4.0 is the same license class as GWHD (ADR-0006); the platform already has the attribution discipline pattern + IP framework §3.1 license inventory wired for CC-BY 4.0. No new license class introduced. Stanford Digital Repository is the same publisher pattern as Zenodo (GWHD) and HuggingFace (AndrzejDD).
- **Multi-corpus held-out validation pattern is explicit.** Pairing Candidate 1 (Stanford, training) with Candidate 2 (EMIT, held-out) honestly addresses the cv-ml hard rule's "different site" requirement. The methane analogue resolves an open question from the substation Stage 1 (which used a same-distribution val split and explicitly noted that as a limitation per ADR-0007).
- **Re-verification discipline is re-affirmed.** This ADR's 2026-05-25 verbatim license verification matches the AndrzejDD 2026-05-25 verification pattern; both candidates surfaced via the parallel `compliance` + `cv-ml` agent research pass and demonstrate the platform's re-verify-at-adoption discipline.

### Negative

- **Architectural lift is materially larger than ADR-0006/ADR-0007.** Those adoptions retrained existing CNNs (`PlantCounter`, `ComponentClassifier`) against new datasets. ADR-0009's adoption workstream must FIRST architect a first neural model for a head that has none today. The architecture choice (step 4 of the integration plan) is itself a meaningful decision that may need its own ADR.
- **Wall-clock multi-day workstream, NOT same-day.** Substation ADR-0007 selection + adoption landed in a single session (~6 hours of compute + authoring). ADR-0009's adoption workstream is realistically 2-5 days because the architecture design + initial training + held-out evaluation + first-iteration debugging cycle for a new model class is intrinsically larger.
- **Mask-generation is an open question.** The Stanford dataset provides per-release ground-truth gas flow rate but NOT necessarily per-pixel plume masks at the satellite scene level. The adapter (step 5) needs to GENERATE per-pixel masks from release-coordinate + wind + atmospheric-dispersion model (e.g. Gaussian plume model or similar). This is a non-trivial inference task; the model card's "Pending — production data plan" section flags it. The adoption workstream's first task before training is to validate the mask-generation approach against the dataset's available metadata.
- **Held-out-site validation against EMIT requires retrieval-product compatibility check.** Stanford controlled releases may use a specific retrieval algorithm per satellite instrument; EMIT V002 plume complexes use EMIT's own retrieval. The trained model must work on BOTH retrieval product surfaces OR the adapter must standardise to one. Tagged as an adoption-workstream debugging question.
- **Stays at `-candidate`, NOT `-shadow`.** Even with the held-out cross-instrument validation pair (Stanford → EMIT), the held-out corpus is NOT a customer site. `-shadow` advancement remains gated on per-tenant Candidate 6 operator LDAR validation.
- **Two sibling methane heads remain at scaffold.** `ogi_plume_unet` adoption blocked on GasVid author-contact OR per-tenant Candidate 6. `tdlas_plume_detector` structurally blocked.

### Out of scope (for this ADR; explicit follow-ups)

- **The first neural architecture decision** for the hyperspectral head. Tagged for the adoption workstream's pre-training architecture-design step. May warrant a sibling ADR if the design choices generate meaningful debate.
- **Per-release mask generation methodology.** The adapter's algorithm for converting (release_coordinate, wind, gas_flow_rate) into per-pixel plume masks at the satellite scene resolution is an adoption-workstream open question.
- **Multi-corpus training expansion.** MethaneMapper UCSB MHS (Candidate 4) MAY be added as supplementary training data if its LICENSE file clears verification in a future re-verification cycle. AVIRIS-NG IS-GEO (Candidate 3) similarly pending verbatim license verification.
- **`-shadow` advancement of `hyperspectral_plume_detector-0.2.0-candidate`.** Requires per-tenant Candidate 6 OR a published held-out-customer-site benchmark.
- **`ogi_plume_unet` adoption.** Tagged for a future ADR-00xx when GasVid author-contact clears OR a tenant onboards with Candidate 6 LDAR data.
- **`tdlas_plume_detector` advancement.** Structurally blocked; tagged for a future per-tenant ADR.
- **Cross-modality fusion.** Hyperspectral + OGI joint quantification (using hyperspectral column density + OGI spatial mask) is a future cv-ml exploration; not blocking for Stage 1.

---

## Alternatives considered

### Alternative A — Adopt NASA EMIT V002 (Candidate 2) directly as Stage 1 training corpus

Rejected for training; adopted for held-out validation per Criterion 7. EMIT V002 is global operational data with algorithmic retrieval-derived ground truth — but the ground truth IS the retrieval (no independent gas-flow rate calibration). Stanford 2024-2025 has KNOWN release rates per event, which is the supervised-learning signal a first neural model needs. EMIT is the right held-out test (cross-instrument, global, operational diversity), not the right training data.

### Alternative B — Wait for MethaneMapper UCSB MHS license verification before Stage 1

Rejected. MethaneMapper has the largest single corpus (1,200+ AVIRIS-NG flight lines) but the LICENSE file inspection requires manual repo-clone + LICENSE-file read. This is a procedural step that the operator IT lead can pursue IN PARALLEL with the Stanford adoption — adoption of Stanford does NOT preclude later MethaneMapper expansion. Sequencing: Stanford first (clean license, ready today); MethaneMapper supplementary later (pending LICENSE verification).

### Alternative C — Defer Stage 1 hyperspectral adoption; prioritise OGI GasVid author-contact

Considered, rejected. The procedural blocker for OGI is genuinely unknown-duration — Stanford academic author-contact for redistribution licensing has historically taken weeks-to-months in similar precedents (per ADR-0005 §Candidate 4 TasselNet author-contact pattern; per ADR-0008 §Candidate 7 GasVid analysis). Deferring hyperspectral Stage 1 indefinitely for OGI's procedural unblocking is worse than landing the hyperspectral adoption now AND pursuing OGI in parallel.

### Alternative D — Adopt for hyperparameter grounding only (NOT first neural model)

Considered, rejected. Hyperparameter grounding (tuning `HYPERSPECTRAL_Z_THRESHOLD` and `HYPERSPECTRAL_MIN_PIXELS` against the Stanford ground truth) would be a smaller workstream BUT would leave the head at `-scaffold` stage (rule-based, no learned parameters). Per the cv-ml hard rule, scaffold-stage heads cannot reach `-prod` regardless of hyperparameter quality — only a learned model can ever advance past `-candidate`. The platform's commitment in `CLAUDE.md` to ship methane heads to customers requires neural-model adoption, not just hyperparameter tuning.

### Alternative E — Adopt Carbon Mapper Modified CC BY-SA via separate non-commercial-use arrangement

Rejected. Carbon Mapper's non-commercial clause is incompatible with the platform's commercial-deployment posture per Selection Criterion 3 + the ADR-0005 Agriculture-Vision research-only-by-default rejection precedent. A separate per-engagement Carbon Mapper commercial agreement would be a multi-month negotiation; outside the platform's near-term Stage 1 scope.

---

## Verification

- **Training corpus URL verified (2026-05-25 at 19:58 UTC)**: `https://purl.stanford.edu/qh001qt3946`
- **Training corpus license string verbatim from host page (2026-05-25)**: "Creative Commons Attribution 4.0 International license (CC BY)" — confirmed via direct WebFetch.
- **Training corpus DOI**: `10.25740/qh001qt3946` (resolved through `https://doi.org/10.25740/qh001qt3946`).
- **Training corpus citation (verbatim from Stanford Digital Repository MODS metadata, 2026-05-25)**:
  > Reuland, F., Adams, T., Kort, E. A., and Brandt, A. R. (2025). *Large-Scale Controlled Methane Releases for Satellite-Based Detection and Emission Quantification of Methane Point-Sources*. Version 5. Stanford Digital Repository. Available at `https://purl.stanford.edu/qh001qt3946/version/5`. `https://doi.org/10.25740/qh001qt3946`.
- **Training corpus dataset version**: 5 (latest as of 2026-05-25; deposited 2026-03-15; creation period 2024-08-02 to 2025-12-31).
- **Training corpus authors**: Frances Reuland (ORCID `0000-0001-9463-7931`), Taylor Adams, Kevin Galvin, Eric A. Kort, Adam R. Brandt.
- **Held-out validation corpus URL verified (2026-05-25 via compliance agent WebFetch)**: `https://doi.org/10.5067/EMIT/EMITL2BCH4PLM.002`
- **Held-out validation corpus license string verbatim (2026-05-25)**: "openly shared, without restriction, in accordance with the EOSDIS Data Use and Citation Guidance" — confirmed via direct WebFetch.
- **Held-out validation corpus version**: V002 (V001 decommissioned 2026-03-26).
- **License snapshot age**: 2026-05-25. Re-verification required at adoption per Selection Criterion 3.

### Cross-references to selection criteria from ADR-0008

- **Criterion 1 hyperspectral (≥ 100 scenes × ≥ 3 emission scales)**: SATISFIED — Stanford 2024-2025 publishes "hundreds of controlled releases" co-registered with 12 satellite instruments. Per-release emission rates designed to mimic short-duration high-emission events (unlit flares — typically 10-1000 kg/h range — span at least 2 of the 3 emission scales; per-event-rate breakdown to be confirmed at corpus inspection).
- **Criterion 2 annotation completeness**: SATISFIED — per-release gas flow rate at 1s resolution + multi-height windspeed at 5s + wind direction + temperature + humidity + soil moisture + cloud cover + solar irradiance + sky images at ~30s. The full meteorological context enables the adapter's mask-generation step (Gaussian or similar atmospheric-dispersion model).
- **Criterion 3 license compatibility**: SATISFIED — CC-BY 4.0 verbatim on host page; SPDX-identified; already in §3.1 license inventory (joining GWHD).
- **Criterion 4 regulatory pathway**: SATISFIED — Stanford Digital Repository is publicly distributed under CC-BY 4.0; no EPA OOOOa / OOOOb evidence-of-record overlay; no NERC CIP / CEII overlay (this is methane, not substation).
- **Criterion 5 SOC 2 / ISO 27001 for commercial vendors**: NOT APPLICABLE — Stanford Digital Repository is an institutional academic publisher, NOT a commercial vendor. Same exemption as Zenodo for GWHD (ADR-0006).
- **Criterion 6 cost cap (≤ USD 25,000)**: SATISFIED — free (publicly distributed academic dataset).
- **Criterion 7 held-out-site validation**: SATISFIED via the **multi-corpus split pattern**: train on Stanford 2024-2025 (2 controlled-release sites in Western US); validate on EMIT V002 (global operational scenes). Different sites + different acquisition modality + cross-instrument generalisation test.
- **Criterion 8 NDAA / supplier-relationships §3.1 alignment**: NOT APPLICABLE — Stanford dataset uses 12 satellite instruments (not drone hardware); EMIT uses ISS imaging spectrometer (not drone hardware). No upstream drone-hardware traceability surface to NDAA-validate.

### Integration plan trace

- **Step 1**: per-dataset adoption is THIS ADR.
- **Step 2**: operator IT lead onboards Stanford Digital Repository per supplier-relationships §4.1.
- **Step 3**: download Candidate 1 corpus to `_external/stanford_hyperspectral_methane_2024_2025/` (gitignored per `.gitignore` `_external/` rule).
- **Step 4**: first-neural-architecture decision (workstream task; may be sibling ADR).
- **Step 5**: `scripts/adapt_stanford_hyperspectral_methane_to_npz.py` adapter (workstream task).
- **Step 6**: `scripts/train_methane_hyperspectral_stanford.py` trainer (workstream task) emits `hyperspectral_plume_detector-0.2.0-candidate` pending promotion-rule pass.
- **Step 7**: held-out evaluation against EMIT V002 (workstream task) — cross-instrument generalisation test.
- **Step 8**: operator IT lead approves + emits `change.merged` with `change_category = "model_version"` per the change-management procedure.

---

## Cross-references

- **Framework ADR**: `docs/adr/ADR-0008-methane-real-data-adoption.md` (this ADR lands the Stage 1 selection ADR-0008 deferred for the hyperspectral head; the `ogi_plume_unet` and `tdlas_plume_detector` deferrals remain in force).
- **Agriculture precedent**: `docs/adr/ADR-0006-gwhd-adoption.md` (Stage 1 first-real-data selection for `plant_count`); same CC-BY 4.0 license class, same Zenodo-shaped academic-publisher pattern as Stanford Digital Repository.
- **Substation precedent**: `docs/adr/ADR-0007-substation-component-classifier-first-real-data-adoption.md` (Stage 1 first-real-data selection for `component_classifier`); demonstrated end-to-end same-day adoption shape that this ADR DOES NOT match (the architectural lift is larger).
- **Solar precedent**: `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md` (MIT-licensed IRSAD adoption — predates the framework-vs-selection ADR split but is the original precedent for license + provenance + adapter discipline).
- **Sibling-domain framework ADRs**: ADR-0004 (substation framework); ADR-0005 (agriculture framework); ADR-0008 (methane framework).
- **Model card**: `ml/cards/oil_gas/methane/hyperspectral_plume_detector.md` — to be updated by the adoption workstream with the Stage 1 adoption sub-section above the existing rule-based scaffold caveat block.
- **Inference head**: `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py` (the `HyperspectralPlumeDetector` class whose `from_pretrained()` contract changes from raising `NotImplementedError` to loading weights at workstream completion).
- **Training scaffold**: NEW — `scripts/train_methane_hyperspectral_stanford.py` to be authored. Existing methane training scaffold at `ml/training/oil_gas/methane/ogi_train.py` is OGI-specific; the hyperspectral trainer is a parallel new file.
- **Adapter**: NEW — `scripts/adapt_stanford_hyperspectral_methane_to_npz.py` to be authored.
- **IP framework**: `compliance/frameworks/intellectual_property.md` §4.2 (the training-data IP row to be populated at adoption workstream completion; CC-BY 4.0 license inventory row §3.1 already covers the license class via the existing GWHD row).
- **Supplier-relationships framework**: `compliance/frameworks/supplier_relationships.md` §4.1 (Stanford Digital Repository supplier-register row to be created at operator IT lead onboarding).
- **Audit-doc follow-up**: `docs/compliance/regulatory-threshold-audit-2026-05-22.md` 49th follow-up (the ADR-0008 framework drafting workstream) + a future 50th follow-up (this ADR's drafting workstream) + a future 51st+ follow-up (the actual adoption workstream's training run + model-card update).
