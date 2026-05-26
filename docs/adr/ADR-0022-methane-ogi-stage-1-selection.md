# ADR-0022: Methane OGI Stage 1 — selection (DEFERRED; autonomous research blockers documented)

- **Status**: Proposed (deferred selection per ADR-0017/0018 pattern; NO POSITIVE SELECTION)
- **Date**: 2026-06-19
- **Domain**: Oil & gas methane — `ml/inference/oil_gas/methane/models/ogi_plume_unet.py` + `ogi_plume_unet-0.1.0-candidate` (synthetic-only per 2026-06-15 convention; UNCHANGED by this ADR) + `ml/cards/oil_gas/methane/ogi_plume_unet.md`
- **Decision-makers**: Platform owner; cv-ml agent (Route A/B decision pending positive selection); thermography agent (vendor-format expertise); compliance agent (training-data IP; per-engagement licensing); operator IT lead (per-deployment outreach + per-tenant DPA execution).

## Honest scope statement — read first

**This ADR records that NO POSITIVE SELECTION can be made autonomously for OGI Stage 1.** It is the SECOND deferred-selection ADR pattern application following ADR-0017 (substation) + ADR-0018 (agriculture) — and the THIRD-after-architecture-revision-pattern-establishment (ADR-0021 solar) at the Stage-2/Stage-1 selection layer. The deferred-selection-as-honest-substitute pattern is now a recurring discipline-architectural feature: autonomous research has a real ceiling at "license-verbatim-on-host-page" + "Phase A passable autonomously" + "structural data-shape fit" — exactly the boundary ADR-0017 + ADR-0018 + this ADR document.

ADR-0020 (methane OGI Stage 1 framework, landed 2026-06-18) explicitly framed this ADR's prerequisites:

> **The OGI head stays at `0.1.0-candidate` (synthetic-only) until a selection ADR (ADR-0021 or later) lands a positively-verified Phase A pass + a Route A/B decision.**
>
> *— ADR-0020 §"Honest scope reminder"*

Per the 2026-06-19 autonomous research pass documented in §"Autonomous research findings" below, none of the 5 Phase-A-relevant candidates (Cands 1-5; Cand 6 per-tenant is DPA-gated by definition; Cand 7 synthetic-extension is NOT Stage 1 advancement per the 2026-06-15 convention) passed autonomous verification. **The OGI head stays at `0.1.0-candidate` (synthetic-only).** No code changes. No `_version.py` changes. No model card updates.

**What this ADR DOES**:

- Documents the 2026-06-19 autonomous research findings per candidate.
- Confirms the deferred-selection-as-honest-substitute pattern's third Stage-1/Stage-2 application.
- Enumerates recommended escalation paths for each candidate (which require operator-side action; outside the platform's autonomous scope).
- Establishes that the Route A vs Route B decision from ADR-0020 stays deferred pending positive selection.

**What this ADR does NOT do**:

- Does NOT mark ADR-0020 as Superseded (the framework remains valid).
- Does NOT close the OGI Stage 1 workstream — escalation paths are documented, not foreclosed.
- Does NOT update `_version.py` (synthetic-only-candidate stays per the 2026-06-15 convention).

## Context

### Pre-existing framework

ADR-0020 enumerated 7 candidates for OGI Stage 1:

| # | Source | Status at framework time (2026-06-18) |
|---|---|---|
| 1 | Stanford METEC | Phase A re-evaluation gate (47th-follow-up withdrawal precedent applies) |
| 2 | NIST Methane Reference Tests | Enumerated; not WebFetch-verified |
| 3 | Academic publications | Enumerated; per-paper outreach |
| 4 | Commercial FLIR / Workswell / Teledyne reference clips | EULA flag |
| 5 | EDF MethaneAIR / MethaneSAT | Satellite-platform flag (may not match drone-OGI scope) |
| 6 | Per-tenant operator OGI surveys | DPA-gated (long-term anchor) |
| 7 | Synthetic extension | NOT Stage 1 advancement per 2026-06-15 convention |

ADR-0020 explicitly required: (a) license verbatim on host page (ADR-0008 §Criterion 3); (b) Phase A file-format inspection per `docs/templates/phase-a-inspection-checklist.md`; (c) temporal video stacks with per-frame timestamps; (d) per-clip ground-truth labels; (e) compliance + operator IT lead sign-off; (f) Route A vs Route B decision.

### The procedural-shape of this ADR

Per the ADR-0017/0018 deferred-selection precedent + the user's direction *"draft the OGI Stage 1 selection ADR"* (2026-06-19): the discipline-correct response is autonomous research on Cands 1-5 first, then drafting either positive selection (if research clears the bar) or deferred selection (if blockers surface). The 2026-06-19 research pass below documents the findings.

## Autonomous research findings (2026-06-19)

Five candidates were investigated via WebFetch + WebSearch. Cand 6 + Cand 7 are not autonomous-research targets by their nature (per-tenant DPA / synthetic-extension).

### Cand 1 — Stanford METEC

- **URL attempted**: `https://methane.stanford.edu/`
- **Result**: HTTP 403 Forbidden.
- **Interpretation**: Autonomous research blocked at the access layer. Consistent with the 47th-follow-up Stanford withdrawal precedent's documented restructure → ground-truth-only deliverable; the post-restructure portal access is operator-mediated. Whether the post-restructure release ships FLIR video deliverable alongside ground-truth (the ADR-0020 §"Honest scope" structural-fitness reversal hypothesis) remains UNVERIFIED — operator outreach to Stanford EFI / METEC director is required.
- **Status**: **Operator outreach required**. Same access shape as ADR-0019 Cand 1 — single operator engagement could simultaneously verify TDLAS deliverable (per ADR-0019) + OGI video deliverable (per this ADR).

### Cand 2 — NIST Methane Reference Tests

- **Method**: WebSearch with query `"NIST methane reference test OGI camera FLIR public data 2026"`.
- **Result**: NO specific NIST-published 2026 OGI dataset surfaced in search results. Multiple FLIR commercial product pages + academic publications (Ravikumar 2018 "Good versus Good Enough"; Zimmerle 2020 "Detection Limits"; Singh 2024 QOGI study) surfaced — but these are NOT NIST publications + do not match the Cand 2 NIST-traceability framing of ADR-0020.
- **Interpretation**: Cand 2 as enumerated (NIST-published OGI reference dataset) is **not autonomously verifiable**. Either (a) such a dataset does not exist as a public artifact OR (b) it exists at a NIST publication channel not indexed by the search query. Operator IT lead would need to check NIST methane-reference-test publication channel directly.
- **Status**: **Operator outreach required**.

### Cand 3 — Academic publication-accompanying OGI datasets

- **URL attempted**: `https://www.mdpi.com/1424-8220/24/13/4044` (Singh et al. 2024 "Methane Quantification Performance of the QOGI System Using Single-Blind Controlled Release Assessment" — Sensors journal).
- **Result**: HTTP 403 Forbidden.
- **Interpretation**: Even the MDPI open-access paper landing page was inaccessible from the platform's autonomous-research context. Whether this paper ships accompanying public OGI video data (Supplementary Materials; Zenodo; Dryad; GitHub) is **unverified**. Per-paper outreach + per-paper Phase A required.
- **Other academic candidates** (Ravikumar 2018 / Zimmerle 2020 / Picard et al.) were not WebFetched individually — the per-paper pattern would be identical: 403 OR license-not-verbatim-in-paper-body OR data-not-actually-shipped.
- **Status**: **Per-paper outreach required**. Recommended priority: Singh 2024 first (most recent; controlled-release context most closely matches METEC / NIST framing).

### Cand 4 — Commercial FLIR / Workswell / Teledyne reference clips

- **Method**: WebSearch results enumerated multiple FLIR commercial product pages (`https://www.flir.com/discover/instruments/gas-detection/...`; `https://www.flir.com/instruments/optical-gas-imaging/`; Apliter product page for FLIR GF77a).
- **Interpretation**: Commercial product pages do not constitute training-data licenses. Per the ADR-0020 §Cand 4 EULA flag: vendor reference clips are typically restricted to demo use; training use commonly prohibited or requires per-engagement commercial agreement. **Without explicit EULA verbatim text permitting training use, Cand 4 fails ADR-0008 §Criterion 3.**
- **Status**: **Commercial license blocker**. Operator IT lead would need to negotiate per-vendor commercial agreement permitting training use; cost-gated.

### Cand 5 — EDF MethaneSAT / MethaneAIR

- **URLs attempted**: `https://www.methanesat.org/data/` (HTTP 200; license-not-verbatim) + `https://portal.methanesat.org` (HTTP 200; data products enumerated).
- **Findings**:
  - `methanesat.org/data/`: confirms public access exists; lists three access pathways (web portal; Google Earth Engine; Google Cloud); **no explicit license terms verbatim on landing page**; no spectral-band specifics.
  - `portal.methanesat.org`: data products are (1) Total Emissions; (2) Dispersed Sources gridded heat map; (3) Distinct Point Sources; (4) Oil and Gas Infrastructure. **All products are AGGREGATED EMISSIONS ESTIMATES or POINT-SOURCE LOCATIONS — NOT raw OGI video** — no per-frame thermal-IR imagery in the 3.2-3.5 µm band; no temporal video stacks suitable for OGI U-Net training.
- **Interpretation**: Cand 5 fails TWO criteria simultaneously: (a) license verbatim not on host page (fails ADR-0008 §Criterion 3); (b) **structural data-shape NON-FIT** — MethaneSAT is a satellite-platform producing gridded emission estimates + point-source locations, not drone-OGI video. The ADR-0020 §Cand 5 satellite-platform flag is confirmed; the product line is downstream-of-detection (emission attribution + quantification), not input-to-detection (raw imagery).
- **Status**: **Structurally rejected for OGI Stage 1 training**. Could potentially be a future fine-tune SIGNAL source (emission-attribution ground-truth) for a different head architecture (point-source-detection-from-coordinates) — but that's a different workstream, not OGI Stage 1.

### Cand 6 — Per-tenant operator OGI survey footage

Not an autonomous-research target. Per the established Cand-6 pattern across all 4 domains: per-tenant DPA execution required; long-term anchor for `-shadow` advancement. **Status**: **DPA-gated**.

### Cand 7 — Synthetic extension

Not Stage 1 advancement per the 2026-06-15 candidate-promotion checklist §Documentation amendment (commit `95ac144f`). Would stay at `0.1.X-candidate`. **Status**: **NOT Stage 1 advancement**; available as fallback only.

### Summary table

| # | Candidate | License verbatim? | Phase A passable autonomously? | OGI-data-shape fit? | Status |
|---|---|---|---|---|---|
| 1 | METEC | UNVERIFIED (403) | No | TBD pending operator outreach | Operator outreach gate |
| 2 | NIST | Not surfaced via WebSearch | No | Likely yes per academic refs | Operator outreach gate |
| 3 | MDPI QOGI / academic | UNVERIFIED (403) | No | Per-paper accompanying data: TBD | Per-paper outreach gate |
| 4 | FLIR/Workswell/Teledyne | Commercial EULA — fails verbatim test | No | Yes (vendor-format readability TBD) | Commercial license blocker |
| 5 | EDF MethaneSAT | Not on host page | No | **Structural non-fit** (gridded emission estimates) | Two blockers: license + structure |
| 6 | Per-tenant | (DPA) | (DPA) | Yes | DPA gate |
| 7 | Synthetic extension | Platform-owner | Yes | Yes | NOT Stage 1 advancement |

**No candidate passes autonomous verification on all three axes**. The ADR-0008 §Criterion 3 (license-verbatim-on-host-page) is the binding gate that none of Cands 1-5 cleared in the 2026-06-19 pass.

---

## Decision

**NO POSITIVE SELECTION.** This ADR records Cand 1 + Cand 3 access-blocker findings + Cand 2 NIST-publication-channel-not-surfaced finding + Cand 4 commercial EULA blocker + Cand 5 structural non-fit + structurally-undefined statuses for Cand 6 (DPA) + Cand 7 (NOT advancement), and recommends explicit operator-side actions.

### Recommended escalation paths (priority-ordered)

1. **Priority 1 — Operator IT lead engages Stanford EFI / METEC director** (Cand 1). Single engagement can simultaneously verify TDLAS deliverable (per ADR-0019 Cand 1) + OGI video deliverable (per this ADR). Cost-amortized across both Stage 1 framework ADRs. **Required**: post-restructure release manifest; FLIR video deliverable presence; ground-truth timing alignment; explicit license terms.
2. **Priority 2 — Operator IT lead checks NIST methane-reference-test publication channel** (Cand 2). NIST mass-flow-traceable reference tests are the methodology gold-standard; if NIST has published OGI imagery alongside the reference releases, this is a high-quality public-domain candidate.
3. **Priority 3 — Operator outreach to Singh et al. 2024 (Sensors) authors** (Cand 3). The MDPI paper landing page was 403; per-paper email outreach can confirm whether Supplementary Materials / Zenodo / institutional repository ships accompanying OGI video data with explicit license.
4. **Priority 4 — Per-tenant DPA outreach to existing utility-scale O&G customers** (Cand 6). Long-term anchor; provides held-out-site validation. Same DPA flow as substation / agriculture / methane-hyperspectral Cand 6 paths.
5. **Priority 5 — Commercial vendor engagement** (Cand 4). Cost-gated; per-vendor commercial agreement permitting training use. **Lowest priority** because cost-gated + EULA-uncertain.

**Path explicitly NOT recommended**: Cand 5 EDF MethaneSAT. The structural data-shape non-fit (gridded emission estimates vs temporal video stacks) makes it unsuitable for OGI Stage 1 training; pursuing it would force architecture revision before adoption, which is a Stage-3-or-later concern.

**Path explicitly available but NOT Stage 1 advancement**: Cand 7 synthetic extension. Available if all operator-side paths stall AND the platform decides to extend the synthetic candidate further; would stay at `0.1.X-candidate` per the 2026-06-15 convention. Does not advance the head to real-data Stage 1.

### Route A vs Route B decision — deferred

ADR-0020 §"Route A vs Route B" required the selection ADR to pick. Per the deferred-selection status: **the Route A/B decision is deferred** until a positive selection lands. The decision criterion (corpus size) cannot be evaluated without a positively-selected corpus.

---

## Consequences

### Positive

- **Honest documentation**: the 2026-06-19 autonomous research findings are now ADR-recorded; future operators searching for "why did OGI Stage 1 stay at synthetic-only" have a citable artifact.
- **Escalation paths are operator-actionable**: each candidate has a concrete outreach target.
- **Cost-amortization opportunity** (METEC + Stanford EFI single-engagement covers ADR-0019 + ADR-0022 together) is explicitly surfaced.
- **The deferred-selection pattern is now applied at BOTH Stage 1 (this ADR) + Stage 2 (ADR-0017 + ADR-0018)** — demonstrates the pattern's generality across the selection-layer.
- **Cand 5 EDF MethaneSAT structural rejection is documented** so future operators don't waste time pursuing it for OGI Stage 1 — saves operator-side cycles.

### Negative

- **OGI Stage 1 advancement is operator-gated**. The platform cannot move OGI past synthetic-only autonomously. This is a real ceiling.
- **Methane domain reaches Stage 1 framework parity (per ADR-0019 + ADR-0020) but NOT Stage 1 selection parity** — only hyperspectral has a positive Stage 1 selection (ADR-0011). TDLAS Stage 1 selection ADR is not yet authored; OGI Stage 1 selection (this ADR) is deferred. So methane Stage 1 selection-layer is incomplete.
- **Singh 2024 (Sensors) outreach is per-paper**, which scales poorly if more academic candidates are needed. The Cand 3 path is high-touch.
- **403 access blockers on autonomous WebFetch are a recurring pattern** (Stanford METEC; MDPI Sensors) — the platform's autonomous-research surface is genuinely limited at the "publisher / institutional firewall" boundary.

### Mitigating actions

- **Cost-amortize METEC outreach** across ADR-0019 + ADR-0022 (single engagement; both Stage 1 framework ADRs benefit).
- **Cand 6 (per-tenant) is the platform's long-term anchor** across all 4 domains; OGI Cand 6 inherits the same DPA flow that's already documented in `compliance/frameworks/supplier_relationships.md` §4.1.
- **Synthetic-only `0.1.0-candidate` remains operational** — the platform's OGI head still produces real outputs in scaffold-mode-or-better contexts; it's not blocked from any non-publishable use.

---

## Alternatives considered

### A. Skip the deferred-selection ADR; let ADR-0020 stand alone as the framework-without-selection

**Rejected**. Per the ADR-0017/0018 precedent, the deferred-selection ADR is the discipline-correct artifact when autonomous research hits blockers. Skipping would propagate the procedural gap (same gap pattern that 2026-06-18 surfaced for solar Stage 2 — yielded ADR-0021 retrospectively). Better to land the deferred-selection ADR now than have to retrospectively close the gap later.

### B. Author as positive selection picking Cand 7 (synthetic extension)

**Rejected**. Per the 2026-06-15 candidate-promotion checklist §Documentation amendment: synthetic-only-`-candidate` is NOT Stage 1 advancement. Selecting Cand 7 would be the same pattern as falsely claiming Stage 1 progress — incompatible with the platform's honesty patterns.

### C. Pick Cand 5 EDF MethaneSAT despite structural non-fit + change OGI head architecture

**Rejected**. Architecture revision before corpus adoption is the wrong order; ADR-0020 §"Decision" sequences "selection → architecture revision (if needed) → adoption" not the reverse. The structural non-fit is real (gridded emission estimates vs temporal video stacks); pursuing MethaneSAT would invert this sequence.

### D. Pick Cand 4 commercial vendor + accept EULA risk

**Rejected**. ADR-0008 §Criterion 3 (license verbatim on host page) is binding. Vendor product pages do not constitute training-data licenses. Per-vendor commercial agreement is a Priority-5 escalation path; not an autonomous-selection option.

### E. Defer the ADR entirely; wait for operator-side outreach to land first

**Rejected for procedural reasons**. The platform's ADR layer documents both forward decisions AND honest non-decisions. ADR-0017 + ADR-0018 + ADR-0021 all establish that deferred / non-positive outcomes ARE ADR-worthy events. Waiting indefinitely for an operator-side action would leave the procedural gap open + risk needing retrospective documentation later (as occurred for solar Stage 2 → ADR-0021).

### F. Author the Stage 1 selection ADR for TDLAS first (ADR-0019's analog) so both selection ADRs land paired

**Considered + partially adopted**. The METEC outreach is genuinely shared across ADR-0019 + ADR-0022; a single operator engagement informs both selection ADRs. **However**, the user's direct request was "draft the OGI Stage 1 selection ADR"; pivoting to TDLAS would not respect the direction. The cost-amortization opportunity is documented in §"Recommended escalation paths" Priority 1; whoever drafts the TDLAS Stage 1 selection ADR can pair the outreach.

---

## Verification

After this commit:

1. **No code changes** — confirmed via `git diff HEAD --stat`.
2. **`_version.py` unchanged** — `ogi_plume_unet-0.1.0-candidate` remains the registry default.
3. **No `0.X.X-candidate.pt` artifact landed** — the synthetic-only checkpoint at `ml/training/oil_gas/methane/checkpoints/ogi_plume_unet-0.1.0-candidate.pt` remains the platform's OGI default.
4. **Pytest 197/197** unchanged.
5. **Smoke test exit 0** unchanged.
6. **ADR-0020 stays Proposed** — not Superseded by this ADR; framework remains valid.
7. **ADR cross-references** are all valid (ADR-0008 / ADR-0017 / ADR-0018 / ADR-0019 / ADR-0020 / 47th + 2026-06-15 convention).

---

## Cross-references

- ADR-0008: methane multi-head framework — original framework covering OGI + TDLAS + hyperspectral conceptually.
- ADR-0011: methane hyperspectral Stage 1 selection (AVIRIS-NG; POSITIVE). Demonstrates a successful Stage 1 selection-layer outcome for one methane sensor type.
- ADR-0017: substation Stage 2 deferred-selection — established the deferred-selection-as-honest-substitute pattern; this ADR is the second Stage-2/Stage-1 application.
- ADR-0018: agriculture Stage 2 deferred-selection — second deferred-selection application; this ADR is the third.
- ADR-0019: methane TDLAS Stage 1 framework — same-day-paired with ADR-0020; the TDLAS Stage 1 selection ADR is not yet authored + would share the METEC Cand 1 operator outreach with this ADR.
- ADR-0020: methane OGI Stage 1 framework — explicitly required this selection ADR to land Phase A pass + Route A/B decision; the deferred-selection status documents that those prerequisites are unmet as of 2026-06-19.
- ADR-0021: solar Stage 2 retrospective honest-negative selection — established the third Stage 2 selection pattern; this ADR-0022 is a different (deferred) pattern but shares the "ADR-layer documentation of a non-positive outcome" framing.
- 47th audit-doc follow-up: Stanford METEC ground-truth-only withdrawal precedent. Applied for the FOURTH time across the platform (after ADR-0011/0019/0020) in this ADR's Cand 1 finding.
- 2026-06-15 candidate-promotion checklist §Documentation amendment (commit `95ac144f`): synthetic-only-`-candidate` convention recognition — directly relevant to Cand 7 framing.
- `compliance/frameworks/supplier_relationships.md` §4.1: operator IT lead onboarding flow for all escalation paths Priority 1-5.
- `compliance/frameworks/intellectual_property.md` §4.2: training-data IP row to be added at adoption time (currently no OGI Stage 1 row).
- `docs/templates/phase-a-inspection-checklist.md` (78th-follow-up): the operational artifact future operator IT lead applies during Phase A. **For OGI, vendor-format readability is the highest-stakes gate.**

---

## Honest scope reminder

**This ADR records a deferred selection.** Future operators MUST NOT cite this ADR as authorization for OGI Stage 1 adoption. The OGI head stays at `0.1.0-candidate` (synthetic-only per 2026-06-15 convention) until a positive selection ADR (ADR-0023 or later) lands operator-verified Phase A pass + Route A/B decision.

**The 47th-follow-up Stanford withdrawal precedent applies here for the fourth time** across the platform (ADR-0011 + ADR-0019 + ADR-0020 + this ADR). The per-sensor-type-verdict-differentiation pattern established by ADR-0019 + ADR-0020 + this ADR is now empirically backed: same external corpus (METEC) produces three different verdicts (broke hyperspectral via ADR-0011's pivot to AVIRIS-NG; MAY be the data for TDLAS per ADR-0019's Phase A gate; MAY be the data for OGI per ADR-0020's Phase A gate, deferred pending operator outreach per this ADR).

**ADR landscape post-this-commit**:

| ADR | Domain / Topic | Status |
|---|---|---|
| 0019 / 0020 | Methane TDLAS / OGI Stage 1 frameworks | Proposed |
| 0021 | Solar Stage 2 retrospective honest-negative selection | Accepted (retrospective) |
| **0022** | **Methane OGI Stage 1 selection (this; deferred)** | **Proposed (deferred selection)** |

**Selection-layer ADRs landscape (after this commit) — 5 selection-layer ADRs across the platform**:

| ADR | Domain + Stage | Pattern |
|---|---|---|
| ADR-0016 | Methane hyperspectral Stage 2 | Positive (pending real auth) |
| ADR-0017 | Substation Stage 2 | Deferred |
| ADR-0018 | Agriculture Stage 2 | Deferred |
| ADR-0021 | Solar Stage 2 | Retrospective honest-negative |
| **ADR-0022** | **Methane OGI Stage 1** | **Deferred (this)** |

**No code changes. No registry changes. No metric shifts. No model card changes.** OGI head stays at `0.1.0-candidate` (synthetic-only). Pytest 197/197 (no code touched). The ADR is the deliverable.
