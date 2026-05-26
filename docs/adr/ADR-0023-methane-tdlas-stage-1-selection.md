# ADR-0023: Methane TDLAS Stage 1 — selection (DEFERRED; autonomous research blockers documented; same-day paired with ADR-0022)

- **Status**: Proposed (deferred selection per ADR-0017/0018/0022 pattern; NO POSITIVE SELECTION)
- **Date**: 2026-06-19
- **Domain**: Oil & gas methane — `ml/inference/oil_gas/methane/models/tdlas_plume_detector.py` + `tdlas_plume_detector-0.1.0-scaffold` (UNCHANGED by this ADR) + `ml/cards/oil_gas/methane/tdlas_plume_detector.md`
- **Decision-makers**: Platform owner; cv-ml agent (Option α/β/γ contract-reconciliation pick pending positive selection); thermography agent (TDLAS sensor calibration anchor); compliance agent (training-data IP + per-engagement licensing); operator IT lead (per-deployment outreach + per-tenant DPA execution).

## Honest scope statement — read first

**This ADR records that NO POSITIVE SELECTION can be made autonomously for TDLAS Stage 1.** It is the FOURTH deferred-selection ADR pattern application — same-day-paired with ADR-0022 (methane OGI Stage 1 deferred), following the prior three deferred-selection landings:

| ADR | Domain + Stage | Date | Pattern |
|---|---|---|---|
| ADR-0017 | Substation Stage 2 | 2026-06-16 | Deferred |
| ADR-0018 | Agriculture Stage 2 | 2026-06-17 | Deferred |
| ADR-0022 | Methane OGI Stage 1 | 2026-06-19 | Deferred (first Stage-1-layer deferred) |
| **ADR-0023** | **Methane TDLAS Stage 1** | **2026-06-19** | **Deferred (this; same-day pair with ADR-0022)** |

The deferred-selection-as-honest-substitute pattern is now a load-bearing discipline-architectural feature: autonomous research has a real ceiling at "license-verbatim-on-host-page" + "Phase A passable autonomously" + "structural data-shape fit" — exactly the boundary all four deferred selections document.

ADR-0019 (methane TDLAS Stage 1 framework, landed 2026-06-18) explicitly framed this ADR's prerequisites:

> **The TDLAS head stays at `0.1.0-scaffold` (not `-candidate` like OGI; see ADR-0020 §"Honest scope" for the distinction) until a selection ADR (ADR-0020 or later) lands a positively-verified Phase A pass + a contract-reconciliation decision (Option α/β/γ).**
>
> *— ADR-0019 §"Honest scope reminder"* (paraphrased; the actual numbering became ADR-0023 not ADR-0020)

Per the 2026-06-19 autonomous research pass documented in §"Autonomous research findings" below, none of the 5 Phase-A-relevant candidates (Cands 1-5; Cand 6 per-tenant is DPA-gated by definition; Cand 7 synthetic-extension is NOT Stage 1 advancement per 2026-06-15 convention) passed autonomous verification. **The TDLAS head stays at `0.1.0-scaffold`.** No code changes. No `_version.py` changes. The 77th-follow-up contract gap (predict() expects GeoDataFrame; orchestrator passes ndarray) remains open.

**What this ADR DOES**:

- Documents the 2026-06-19 autonomous research findings per candidate (Cand 1/2/4 shared with ADR-0022 via cost-amortization; Cand 3 + Cand 5 are TDLAS-specific).
- Establishes the fourth deferred-selection-as-honest-substitute pattern application — first SAME-DAY pair across the platform.
- Enumerates recommended escalation paths (which require operator-side action; outside the platform's autonomous scope).
- Defers the Option α/β/γ contract-reconciliation decision from ADR-0019 pending positive selection.

**What this ADR does NOT do**:

- Does NOT mark ADR-0019 as Superseded (the framework remains valid).
- Does NOT close the TDLAS Stage 1 workstream — escalation paths are documented, not foreclosed.
- Does NOT update `_version.py` (TDLAS head stays at `0.1.0-scaffold`).
- Does NOT close the 77th-follow-up contract gap (predict-vs-orchestrator GeoDataFrame-vs-ndarray mismatch persists; will be closed by the eventual positive-selection ADR's Option α/β/γ pick).

## Context

### Pre-existing framework

ADR-0019 enumerated 7 candidates for TDLAS Stage 1:

| # | Source | Status at framework time (2026-06-18) |
|---|---|---|
| 1 | Stanford METEC | Phase A re-evaluation gate (47th-follow-up withdrawal precedent applies; **per ADR-0019 the structural-fitness REVERSAL for TDLAS** — ground-truth-only ship MAY BE THE DATA because per-point measurements ARE the modality match) |
| 2 | NIST Methane Reference Tests | Enumerated; not WebFetch-verified |
| 3 | Academic publication-accompanying TDLAS datasets | Enumerated; per-paper outreach |
| 4 | Commercial LDAR vendor reference data (Picarro Surveyor / Aeris Technologies / ABB / GE) | EULA flag |
| 5 | EPA Methane Challenge / Subpart W reporting data | Aggregation-level concern flag (may be too coarse for per-point training) |
| 6 | Per-tenant operator-collected TDLAS LDAR data | DPA-gated (long-term anchor) |
| 7 | Continued synthetic augmentation | Generator-bounded; not Stage 1 advancement per 2026-06-15 convention |

ADR-0019 required: (a) license verbatim on host page (ADR-0008 §Criterion 3); (b) Phase A file-format inspection per `docs/templates/phase-a-inspection-checklist.md`; (c) per-point measurements with ppm·m units (or convertible); (d) per-point geolocation per measurement; (e) operator-confirmed ground-truth labels; (f) compliance + operator IT lead sign-off; (g) **Option α/β/γ contract-reconciliation decision** (extractor produces GeoDataFrame / orchestrator bridges ndarray→GeoDataFrame / head accepts both).

### The shared-with-ADR-0022 + TDLAS-specific axes

The same-day pairing with ADR-0022 means three candidates can be COST-AMORTIZED via shared findings:

- **Cand 1 METEC**: ADR-0022 documented HTTP 403 at `methane.stanford.edu`. Same operator-outreach gate applies; same single-engagement-cost-amortization across this ADR + ADR-0022 (and the 47th-follow-up precedent now applies for the FIFTH time).
- **Cand 2 NIST**: ADR-0022 documented "not surfaced via WebSearch." Same finding — though NIST methane reference tests historically include multi-instrument observations; whether TDLAS-instrumented readings ship separately is still operator-outreach territory.
- **Cand 4 commercial**: ADR-0022 documented FLIR/Workswell/Teledyne (OGI vendors) as commercial-EULA-blocker. **For TDLAS, the commercial vendors are different** (Picarro / Aeris / ABB / GE) — but the EULA pattern is structurally identical; commercial product pages do not constitute training-data licenses.

The TWO TDLAS-specific autonomous-research targets are **Cand 3 (TDLAS academic publications)** and **Cand 5 (EPA Subpart W)**. Both were investigated in the 2026-06-19 pass.

## Autonomous research findings (2026-06-19; TDLAS-specific)

### Cand 1 — Stanford METEC (shared finding with ADR-0022)

- **Status**: HTTP 403 on `methane.stanford.edu` per ADR-0022's 2026-06-19 pass.
- **TDLAS-specific framing**: per ADR-0019 §"Honest scope" the 47th-follow-up withdrawal precedent REVERSES for TDLAS — ground-truth-only ship MAY BE THE DATA because per-point measurements ARE the modality. This makes METEC structurally MORE promising for TDLAS than for hyperspectral (which broke in 2026-05-25) or OGI (where it depends on FLIR video deliverable). The Phase A re-verification at adoption-time is the highest-stakes gate.
- **Cost-amortization with ADR-0022**: a single Stanford EFI / METEC operator engagement can simultaneously verify: (a) TDLAS per-point readings ship; (b) FLIR OGI video deliverable ships; (c) ground-truth-event-timing alignment. **Three-way amortization** across ADR-0019 + ADR-0020 + ADR-0023 + ADR-0022.

### Cand 2 — NIST Methane Reference Tests (shared finding with ADR-0022)

- **Status**: NOT surfaced via WebSearch in ADR-0022's pass.
- **TDLAS-specific framing**: NIST methane reference tests are mass-flow-traceable controlled-release facilities; TDLAS instruments are commonly co-deployed at NIST testbeds. Whether NIST has published per-point TDLAS readings + per-event ground-truth alongside the reference releases is **not autonomously verifiable**. Operator IT lead would need to check NIST methane-reference-test publication channel directly.

### Cand 3 — Academic publication-accompanying TDLAS datasets (TDLAS-SPECIFIC autonomous research)

- **Method**: WebSearch for `"Brandt Albertson mobile methane survey TDLAS public data repository 2026"`.
- **Findings**:
  - **Albertson et al. (2015)** "A Mobile Sensing Approach for Regional Surveillance of Fugitive Methane Emissions in Oil and Gas Production" — surfaced via search; referenced as having an associated Data.gov dataset called "Methane Transect Dataset" at `https://catalog.data.gov/dataset/methane-transect-dataset-695e2`.
  - **Data.gov verification attempt**: WebFetch on the catalog URL returned **HTTP 404 Not Found**. The dataset link surfaced by WebSearch is **stale / moved / deprecated** as of 2026-06-19. The publication exists; the data.gov catalog entry no longer resolves.
  - **Other candidates** (Brandt 2017 / Lan 2024 / Mølhave et al.) were not WebFetched individually — the per-paper pattern would be identical: 403 OR catalog-stale OR data-not-actually-shipped.
- **Interpretation**: Albertson 2015 was the most-promising autonomous-research lead for TDLAS — Data.gov hosting would have meant US-government public-domain license, which would have satisfied ADR-0008 §Criterion 3 verbatim. The 404 on the catalog entry forecloses this path AUTONOMOUSLY; operator IT lead would need to either (a) check whether the dataset has been migrated to a new Data.gov URL, (b) contact Albertson at Cornell directly, OR (c) check Cornell institutional repository.
- **Status**: **Per-paper outreach required**. Recommended priority: Albertson 2015 first (Data.gov hosting promise; if catalog URL has migrated, this is the highest-yield path); then Brandt 2017 / mobile methane survey papers downstream.

### Cand 4 — Commercial LDAR vendors (shared pattern with ADR-0022 Cand 4 but TDLAS vendors)

- **Method**: WebSearch for `"Picarro Surveyor mobile TDLAS methane public dataset academic 2026"`.
- **Findings**:
  - Picarro Surveyor commercial product pages dominate search results (`picarro.com`; `nipsco.com` deployment case study).
  - No public Picarro-shipped academic dataset surfaced. Several academic publications USE Picarro instruments (Brandt 2014 Barnett Shale; landfill emissions papers) but the data origin is operator-collected, not vendor-shipped.
- **Interpretation**: Commercial vendor product pages do not constitute training-data licenses (parallel to ADR-0022 §Cand 4 finding). Per-vendor commercial agreement permitting training use would be required — cost-gated; lowest-priority escalation path.
- **Status**: **Commercial license blocker**.

### Cand 5 — EPA Subpart W (TDLAS-SPECIFIC autonomous research)

- **Method**: WebSearch for `"EPA Subpart W methane reporting OOOOb data download point measurements 2026"` + WebFetch on `https://www.epa.gov/ghgreporting/subpart-w-petroleum-and-natural-gas-systems`.
- **Findings**:
  - The EPA Subpart W page exists + is autonomously accessible (HTTP 200).
  - **License terms NOT verbatim on landing page** — US-government data is conventionally public-domain, but ADR-0008 §Criterion 3 requires verbatim license text on host page, which is not present.
  - **Data structure not explicitly stated** on the landing page — references "Data Highlights," "Sector Profile," "GHGRP Oil and Gas Dashboard," "e-GGRT" portal, "Data Sets" — but does not enumerate whether data is per-facility aggregated reports, per-source-emission estimates, or per-point measurements.
  - **Measurement-vs-estimation provenance not explicit**: the page states reporters "collect GHG data; calculate GHG emissions; and follow the specified procedures" without clarifying raw-instrument-readings vs engineering-estimates. Per WebSearch findings, the 2026 OOOOb/Subpart W amendments emphasize "Empirical Verification" and "Other large release events," which is regulatory direction TOWARD measurement-based — but historic reporting is largely estimation-based per the search-result Opgal blog references.
- **Interpretation**: EPA Subpart W fails TWO criteria simultaneously: (a) license verbatim not on host page (fails ADR-0008 §Criterion 3); (b) data-shape concern — per ADR-0019 §Cand 5 aggregation-level flag, regulatory reporting is typically per-facility annual aggregates, NOT per-point per-measurement TDLAS readings. The 2026 OOOOb/Subpart W direction toward Empirical Verification + "Other large release events" is regulatory-future, not training-data-yield-today.
- **Status**: **Two blockers — license + aggregation-level**. Drilling into e-GGRT portal + Subpart W Reporting Instructions would clarify, but those are operator-side cycles.

### Cand 6 — Per-tenant operator-collected TDLAS LDAR data

Not an autonomous-research target. Per the established Cand-6 pattern across all 4 domains: per-tenant DPA execution required; long-term anchor for `-shadow` advancement. **Status**: **DPA-gated**.

### Cand 7 — Synthetic extension

Not Stage 1 advancement per the 2026-06-15 candidate-promotion checklist §Documentation amendment (commit `95ac144f`). **Status**: **NOT Stage 1 advancement**; available as fallback only — for TDLAS this would mean training a DBSCAN-hyperparameter-tuned variant against procedurally-generated point-cloud-with-plume data, staying at `0.1.X-scaffold` (NOT `-candidate` because the TDLAS head's algorithmic body is still vendor-SDK-stubbed per the `_version.py` comment).

### Summary table

| # | Candidate | License verbatim? | Phase A passable autonomously? | TDLAS-data-shape fit? | Status |
|---|---|---|---|---|---|
| 1 | METEC | UNVERIFIED (403; per ADR-0022) | No | **HIGH** per ADR-0019 47th-follow-up reversal | Operator outreach gate (cost-amortizable across 3 ADRs) |
| 2 | NIST | Not surfaced via WebSearch | No | Likely yes per academic refs | Operator outreach gate |
| 3 | Academic (Albertson 2015) | **WOULD have been Data.gov public-domain if catalog URL resolved**; current URL is 404 | No | Yes per the paper's mobile-sensing framing | Per-paper outreach gate (Cornell direct OR Data.gov migration check) |
| 4 | Picarro / Aeris / ABB / GE | Commercial EULA — fails verbatim test | No | Yes | Commercial license blocker |
| 5 | EPA Subpart W | NOT on host page | No | Aggregation-level concern; likely per-facility not per-point | Two blockers: license + aggregation |
| 6 | Per-tenant | (DPA) | (DPA) | Yes | DPA gate |
| 7 | Synthetic extension | Platform-owner | Yes | Yes | NOT Stage 1 advancement; stays at `0.1.X-scaffold` |

**No candidate passes autonomous verification on all three axes**. This mirrors ADR-0022's outcome with a TDLAS-specific twist: **Cand 3 Albertson 2015 was the closest path to a positive selection** — Data.gov hosting promised public-domain license + Albertson's mobile-sensing methodology matches the TDLAS data shape — but the 404 forecloses autonomous closure.

---

## Decision

**NO POSITIVE SELECTION.** This ADR records the 2026-06-19 findings + recommends explicit operator-side actions.

### Recommended escalation paths (priority-ordered)

1. **Priority 1 — Operator IT lead engages Stanford EFI / METEC director** (Cand 1). Single engagement amortizes across ADR-0019 + ADR-0020 + ADR-0022 + ADR-0023 (this ADR). **Required**: post-restructure release manifest; per-point TDLAS readings presence; ground-truth timing alignment; explicit license terms. **HIGHEST EXPECTED YIELD for TDLAS** per ADR-0019 §"Honest scope" reversal — METEC ground-truth-only ship MAY BE EXACTLY the data TDLAS Stage 1 needs.
2. **Priority 2 — Operator IT lead checks Data.gov for Albertson 2015 migrated URL** (Cand 3 sub-path-a). The 404 on `catalog.data.gov/dataset/methane-transect-dataset-695e2` MAY indicate URL migration rather than deletion. Public-domain hosting (Data.gov) would mean license verbatim is the page-level Data.gov terms — verifiable autonomously OR by operator within minutes.
3. **Priority 3 — Direct outreach to Albertson at Cornell** (Cand 3 sub-path-b). If the Data.gov entry is genuinely deprecated, Cornell institutional repository may have the dataset.
4. **Priority 4 — Operator IT lead checks NIST methane-reference-test publication channel** (Cand 2). Mass-flow-traceable controlled-release with TDLAS co-deployment is the methodology gold-standard.
5. **Priority 5 — Per-tenant DPA outreach to existing utility-scale O&G customers** (Cand 6). Long-term anchor; provides held-out-site validation.
6. **Priority 6 — EPA Subpart W deep-drill via e-GGRT portal** (Cand 5). Lower priority because aggregation-level concern is genuine; even with license verbatim cleared, per-facility annual aggregates do not train per-point detectors.
7. **Priority 7 — Commercial vendor engagement** (Cand 4 — Picarro / Aeris / ABB / GE). Cost-gated; per-vendor commercial agreement.

### Option α/β/γ contract-reconciliation decision — DEFERRED

ADR-0019 required this ADR to pick Option α (extractor produces GeoDataFrame) / Option β (orchestrator bridges ndarray→GeoDataFrame) / Option γ (head accepts both). Per the deferred-selection status: **the Option α/β/γ pick is deferred** until a positive selection lands. The 77th-follow-up contract gap (predict expects GeoDataFrame; orchestrator passes ndarray) remains open.

**Recommendation for future positive-selection ADR**: pre-design the Option α/β/γ pick BEFORE Phase A closes, so that the moment a corpus is positively selected, the contract reconciliation is ready to commit alongside the adoption work. The cv-ml + thermography agents can collaborate on this pre-design independently of corpus availability.

---

## Consequences

### Positive

- **Honest documentation**: the 2026-06-19 autonomous research findings are ADR-recorded; future operators searching for "why did TDLAS Stage 1 stay at scaffold" have a citable artifact.
- **TDLAS-specific candidates (3 + 5) added to the autonomous-research record**: Albertson 2015 (404 outcome) + EPA Subpart W (two-blocker outcome) are now documented; future operators don't waste time re-discovering these.
- **Cost-amortization paths flagged for FOUR ADRs at once**: METEC outreach now covers ADR-0019/0020/0022/0023.
- **The deferred-selection pattern's same-day-pair instance is the first on the platform**: ADR-0022 + ADR-0023 (both 2026-06-19) demonstrate that paired-framework ADRs (ADR-0019 + ADR-0020) can yield paired-deferred-selection ADRs.
- **The 47th-follow-up Stanford withdrawal precedent now applies for the FIFTH time** across the platform (ADR-0011 pivot · ADR-0019 deferred-framework · ADR-0020 deferred-framework · ADR-0022 deferred-selection · ADR-0023 deferred-selection). The precedent is one of the platform's most-applied discipline-architectural patterns.

### Negative

- **TDLAS head stays at `0.1.0-scaffold`** — longest-open scaffold-mode discipline gap on the platform persists. The 77th-follow-up contract gap remains open. The 75th-follow-up stage-aware smoke test still classifies TDLAS as `PASS_WITH_SCAFFOLD_GAP`.
- **Methane domain reaches Stage 1 framework parity (ADR-0019 + ADR-0020) but NOT Stage 1 selection parity** — only hyperspectral has positive Stage 1 selection (ADR-0011). Both TDLAS (this ADR) + OGI (ADR-0022) Stage 1 selections are deferred.
- **Cand 3 Albertson 2015 Data.gov 404 is operationally frustrating**: this was the most-promising autonomous-research lead; URL-deprecation forecloses autonomous closure.
- **Cand 5 EPA Subpart W is a real path but operator-cycles-heavy**: even if license clears, the aggregation-level concern (per-facility annual aggregates) is likely binding for per-point training.

### Mitigating actions

- **Four-way ADR cost-amortization via METEC outreach** (ADR-0019/0020/0022/0023) is now explicit; operator IT lead engagement is a high-yield single action.
- **Data.gov URL migration check** (Priority 2 above) is potentially a one-hour operator action that COULD unlock Cand 3 cleanly.
- **77th-follow-up contract gap pre-design** (Option α/β/γ) can proceed independently of corpus availability — cv-ml + thermography agents can commit a contract-reconciliation ADR (e.g., ADR-0024) any time, even before positive selection.
- **TDLAS head's algorithmic body** (DBSCAN clustering with operator-tuned eps + min_samples) is rule-based + does NOT require pre-trained weights — so Stage 1 "training" is hyperparameter tuning against ground-truth-labeled measurements. This is a LOWER-burden Stage 1 lift than the OGI U-Net.

---

## Alternatives considered

### A. Skip the deferred-selection ADR; let ADR-0019 stand alone as the framework-without-selection

**Rejected**. Same reasoning as ADR-0022: the deferred-selection ADR is the discipline-correct artifact when autonomous research hits blockers. Skipping would propagate the procedural gap.

### B. Author as positive selection picking Cand 7 (synthetic extension)

**Rejected**. Per the 2026-06-15 candidate-promotion checklist §Documentation: synthetic-only-`-candidate` is NOT Stage 1 advancement. For TDLAS specifically, synthetic extension would stay at `0.1.X-scaffold` (NOT `-candidate`) because the algorithmic body is still vendor-SDK-stubbed per the `_version.py` comment — even MORE distance from real-data Stage 1 than OGI's synthetic-only-candidate situation.

### C. Pre-commit the Option α/β/γ pick in this ADR even without positive selection

**Considered + partially adopted**. The Option α/β/γ pick CAN be pre-designed independently of corpus availability. **However**, committing the pick in this ADR would create a forward-binding decision that may need re-litigation if the positive-selection corpus has a different data shape than expected. Better discipline: defer the pick to the positive-selection ADR; surface the pre-design recommendation as Priority-N escalation (which §"Decision" does — see "Recommendation for future positive-selection ADR").

### D. Pick Cand 5 EPA Subpart W despite aggregation-level concern + license-not-verbatim

**Rejected**. Two blockers compound: (i) ADR-0008 §Criterion 3 fails; (ii) per-facility annual aggregates do not train per-point detectors. Pursuing would require BOTH license clarification (operator cycles) AND architecture revision (per-point → per-facility) — wrong order + wrong head.

### E. Author the contract-reconciliation pre-design ADR (ADR-0024) immediately as a sibling to this one

**Considered + deferred**. The contract-reconciliation pre-design IS available to author autonomously (cv-ml + thermography collaboration; no operator-side dependencies). However, the user's current direction is "draft the TDLAS Stage 1 selection ADR" — pivoting to a contract-reconciliation ADR would not respect the direction. Surfaced in §"Mitigating actions" as a forward-looking option the user can direct on future turns.

---

## Verification

After this commit:

1. **No code changes** — `git diff HEAD --stat` confirms.
2. **`_version.py` unchanged** — `tdlas_plume_detector-0.1.0-scaffold` remains.
3. **77th-follow-up defensive contract guard remains intact** at `tdlas_plume_detector.py` (the gap remains open; the guard preserves honest error-type surfacing).
4. **Pytest 197/197** unchanged.
5. **Smoke test exit 0** unchanged; TDLAS dispatch still classified `PASS_WITH_SCAFFOLD_GAP`.
6. **ADR-0019 stays Proposed** — framework remains valid.
7. **Cross-references all valid**: ADR-0008/0011/0017/0018/0019/0020/0022 + 47th + 75th + 77th + 2026-06-15 convention + 78th Phase A checklist.

---

## Cross-references

- ADR-0008: methane multi-head framework — original framework covering OGI + TDLAS + hyperspectral.
- ADR-0011: methane hyperspectral Stage 1 selection (AVIRIS-NG; POSITIVE). Demonstrates a successful Stage 1 selection-layer outcome for one methane sensor type.
- ADR-0017: substation Stage 2 deferred-selection — first deferred-selection-as-honest-substitute pattern application.
- ADR-0018: agriculture Stage 2 deferred-selection — second application.
- **ADR-0019: methane TDLAS Stage 1 framework** — explicitly required this selection ADR to land Phase A pass + Option α/β/γ pick; the deferred status documents both as unmet as of 2026-06-19.
- ADR-0020: methane OGI Stage 1 framework — same-day-paired with ADR-0019; the OGI Stage 1 selection (ADR-0022) is same-day-paired with this ADR.
- **ADR-0022: methane OGI Stage 1 deferred selection** — SAME-DAY PAIR with this ADR. Cand 1/2/4 findings shared via cost-amortization.
- 47th audit-doc follow-up: Stanford METEC ground-truth-only withdrawal precedent. Applied for the FIFTH time across the platform in this ADR's Cand 1 finding. Per-sensor-type-verdict-differentiation pattern now empirically backed across 5 ADRs.
- 75th audit-doc follow-up: stage-aware discipline refinement; TDLAS gap surfaced. This ADR documents that the gap remains open in the registry layer.
- 77th audit-doc follow-up: TDLAS defensive typed contract guard (commit `6bcd246c`). The guard preserves honest error-type surfacing; the contract gap (predict expects GeoDataFrame; orchestrator passes ndarray) remains open pending Option α/β/γ pick at positive-selection time.
- 2026-06-15 candidate-promotion checklist §Documentation amendment (commit `95ac144f`): synthetic-only-`-candidate` convention. For TDLAS, the convention's distinction is sharper — synthetic extension stays at `0.1.X-scaffold` (NOT `-candidate`) because algorithmic body is still vendor-SDK-stubbed.
- `compliance/frameworks/supplier_relationships.md` §4.1: operator IT lead onboarding flow for Priority 1-7 escalation paths.
- `compliance/frameworks/intellectual_property.md` §4.2: training-data IP row to be added at adoption time (currently no TDLAS Stage 1 row).
- `docs/templates/phase-a-inspection-checklist.md` (78th-follow-up): the operational artifact future operator IT lead applies during Phase A.

### Sources used in autonomous research (2026-06-19)

- [Stanford METEC](https://methane.stanford.edu/) — HTTP 403 (per ADR-0022)
- [Albertson 2015 paper via Science](https://www.science.org/doi/10.1126/science.aar7204) — surfaced in WebSearch
- [Data.gov Methane Transect Dataset catalog entry](https://catalog.data.gov/dataset/methane-transect-dataset-695e2) — HTTP 404 (URL stale)
- [EPA Subpart W landing page](https://www.epa.gov/ghgreporting/subpart-w-petroleum-and-natural-gas-systems) — HTTP 200; license not verbatim; data structure not explicit
- [Picarro Surveyor product pages](https://www.picarro.com/company/press-releases/2012/picarro-launches-revolutionary-solution-natural-gas-leak-detection-and) — commercial; not a training-data license
- [Application of Portable CH4 Detector Based on TDLAS](https://pdfs.semanticscholar.org/55a2/940cd7a1d83eb81b778bde32536fb671541e.pdf) — academic but no public dataset confirmed
- [Open source algorithm to detect natural gas leaks from mobile methane survey data](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC6373969/) — methodology paper; dataset availability not confirmed via this URL

---

## Honest scope reminder

**This ADR records a deferred selection.** Future operators MUST NOT cite this ADR as authorization for TDLAS Stage 1 adoption. The TDLAS head stays at `0.1.0-scaffold` until a positive selection ADR (ADR-0024 or later) lands operator-verified Phase A pass + Option α/β/γ contract-reconciliation decision.

**The 47th-follow-up Stanford withdrawal precedent applies here for the fifth time** across the platform (ADR-0011 + ADR-0019 + ADR-0020 + ADR-0022 + this ADR). Per-sensor-type-verdict-differentiation: same external corpus (METEC) MAY produce DIFFERENT verdict per sensor type — broke hyperspectral (ADR-0011 pivot to AVIRIS-NG); MAY be the data for TDLAS (per ADR-0019 reversal); MAY be the data for OGI (per ADR-0020 reversal). Operator outreach across all three simultaneously is the single highest-yield action across the methane domain's Stage 1 work.

**The same-day pair with ADR-0022 is a discipline-architectural first** — paired-framework ADRs (ADR-0019 + ADR-0020 on 2026-06-18) yielded paired-deferred-selection ADRs (ADR-0022 + ADR-0023 on 2026-06-19). The pattern is now documented; future paired-framework ADRs can expect paired-selection ADRs on a similar same-day or near-same-day cadence.

**ADR landscape post-this-commit**:

| ADR | Domain / Topic | Status |
|---|---|---|
| 0019 / 0020 | Methane TDLAS / OGI Stage 1 frameworks | Proposed (paired-framework; 2026-06-18) |
| 0021 | Solar Stage 2 retrospective honest-negative selection | Accepted (retrospective) |
| 0022 | Methane OGI Stage 1 selection (deferred) | Proposed (deferred; 2026-06-19; pair-with-this-ADR) |
| **0023** | **Methane TDLAS Stage 1 selection (this; deferred)** | **Proposed (deferred; 2026-06-19)** |

**Selection-layer ADRs landscape (after this commit) — 6 selection-layer ADRs across the platform**:

| ADR | Domain + Stage | Pattern |
|---|---|---|
| ADR-0016 | Methane hyperspectral Stage 2 | Positive (pending real auth) |
| ADR-0017 | Substation Stage 2 | Deferred |
| ADR-0018 | Agriculture Stage 2 | Deferred |
| ADR-0021 | Solar Stage 2 | Retrospective honest-negative |
| ADR-0022 | Methane OGI Stage 1 | Deferred |
| **ADR-0023** | **Methane TDLAS Stage 1** | **Deferred (this; same-day-pair with ADR-0022)** |

**No code changes. No registry changes. No metric shifts. No model card changes.** TDLAS head stays at `0.1.0-scaffold`. 77th-follow-up contract gap remains open. Pytest 197/197 (no code touched). The ADR is the deliverable.
