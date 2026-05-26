# ADR-0015: Methane hyperspectral_plume_detector Stage 2 — candidate framework

- **Status**: Proposed
- **Date**: 2026-06-07
- **Domain**: Oil & gas methane — `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector_neural.py` + `ml/training/oil_gas/methane/checkpoints/hyperspectral_plume_detector-0.2.0-candidate.pt` + `ml/cards/oil_gas/methane/hyperspectral_plume_detector.md`
- **Decision-makers**: Platform owner; cv-ml agent (training pipeline + per-pixel CNN discipline per ADR-0010); compliance agent (training-data IP + per-tenant DPA flow-through + supplier-relationships §4.1 onboarding); operator IT lead (per-deployment); per-tenant counsel (where LDAR operator data is the candidate source).

## Honest scope statement — read first

This ADR is the **Stage 2 framework** for methane's `hyperspectral_plume_detector` head — extending the Stage 1 adoption (ADR-0011, AVIRIS-NG California 2016-2017, supersedes withdrawn ADR-0009) to address the documented operational limitation:

**AVIRIS-NG California is single-state, single-instrument scope.** The 57th-follow-up's EMIT V002 cross-instrument held-out evaluation surfaced this concretely: in-distribution F1 = 0.9943 vs cross-instrument F1 = 0.6220 (with precision 1.0000 / recall 0.4514). The CNN finds plume CORES at perfect precision but underestimates extent on EMIT data — likely from sensitivity-profile mismatch between AVIRIS-NG matched-filter retrieval and EMIT satellite retrieval at 60m resolution.

Stage 2's purpose is to enumerate candidate corpora that would extend the head beyond California / AVIRIS-NG — either toward global scope (satellite or other airborne) or toward per-tenant operator data with held-out-site-grounding.

**This ADR does NOT make the selection.** Per the framework precedents (ADR-0004 / ADR-0005 / ADR-0008 / ADR-0012 / ADR-0013 / ADR-0014), the selection requires:

1. **Operator IT lead** onboarding per `compliance/frameworks/supplier_relationships.md` §4.1.
2. **Platform owner** sign-off on cost and integration roadmap.
3. **Per-tenant counsel** review (where LDAR operator data is the candidate — methane plume data may carry commercial-sensitivity beyond standard utility patterns).
4. **Compliance agent** sign-off on IP framework §4.2.

The current `hyperspectral_plume_detector-0.2.0-candidate` **stays at `-candidate` regardless of this ADR**. Stage 2 adoption advances toward `-shadow` (held-out-customer-site evaluation per cv-ml hard rule) but does not bypass it.

**License verification status per candidate is honestly stated as of 2026-06-07 — the WebFetch-verified verbatim license check from the host page was NOT performed today**. Candidates 1-3 inherit ADR-0008 + ADR-0011 verification snapshots; candidates 4-7 are new enumerations requiring per-deployment verification.

## Context

### Current state — `hyperspectral_plume_detector-0.2.0-candidate` posture

Per ADR-0010 (architecture) + ADR-0011 (corpus) + the 57th + 68th + 72nd follow-ups:

- **Training corpus**: AVIRIS-NG California 2016-2017 (DOI `10.3334/ORNLDAAC/1727`; Thorpe et al. 2019). CC0 via NASA Earth Science Data Policy default. **100 flight lines / 90 train + 10 val per-flight split / 87,068 train + 10,000 val tiles at 64×64 px single-channel column density (ppm·m)**.
- **Architecture**: per-pixel CNN per ADR-0010 Option (a); ~130K params (verified count per the 68th-follow-up M4 fix).
- **In-distribution metrics**: best-epoch (8/10) val F1 = 0.9943; precision 0.9920; recall 0.9966; reachable_buckets 3/3 (all emission scales).
- **Cross-instrument held-out** (57th follow-up, EMIT V002, 30 global plume complexes): F1 = 0.6220; precision 1.0000; recall 0.4514. Documented as the realistic floor for fundamentally-different-instrument-and-retrieval deployments.
- **Honest scope (per model card)**: "California-only geographic scope" — single-state training; production deployments at other geographic/atmospheric/instrument distributions may degrade.
- **End-to-end orchestrator path**: validated 71st-follow-up (smoke test). The 70th-follow-up Critical fix wired `HyperspectralPlumeDetectorNeural.from_pretrained()` (replacing the rule-based class). The 68th-follow-up documented the 0.2.0a-baseline epoch-4-vs-best provenance discrepancy.

### TDLAS scaffold-mode gap (separate workstream)

The 75th-follow-up surfaced a TDLAS contract gap: `TdlasPlumeDetector.predict()` expects a GeoDataFrame but the orchestrator passes raw ndarray. **This ADR does NOT address TDLAS** — TDLAS is a separate sensor type with a separate Stage 1 adoption path (currently 0.1.0-scaffold, no Stage 1 ADR exists). Future TDLAS adoption would warrant its own framework ADR analogous to this one. The 75th-follow-up's `PASS_WITH_SCAFFOLD_GAP` classification is the discipline-honest treatment of that gap.

### Documented limitation — geographic + instrument scope

The model card's "Honest scope caveat 2" (current canonical section):

> **California-only training geographic scope.** AVIRIS-NG California 2016-2017 is single-state scope. Production deployments at other geographic / atmospheric / instrument distributions may degrade. Held-out validation against NASA EMIT V002 (different instrument, global scope) is the next step per ADR-0011 §Integration Plan Step 8 — done in the 57th follow-up; F1 = 0.62 cross-instrument vs 0.99 in-distribution.

Stage 2's target: extend training corpus to (a) other geographic regions, (b) other instruments, OR (c) per-tenant LDAR-operator data — addressing one or more of these axes.

### Why Stage 2 work matters now (2026-06-07)

Three triggers:

1. **76th-follow-up scorecard identifies methane Stage 2 framework as the third HIGH-priority workstream-B item** (after substation/ADR-0013 + agriculture/ADR-0014). Today completes workstream B's framework-ADR parity across all four domains.
2. **One-ADR-per-day cadence discipline** — established ADR-0013 + ADR-0014. Today's ADR-0015 maintains the cadence; selection ADRs are scoped for future iterations.
3. **Methane is the only domain with a documented cross-instrument held-out** (57th follow-up, EMIT V002). The empirical evidence for Stage 2's target gap is strongest for methane — F1 dropped from 0.99 → 0.62 cross-instrument. Stage 2 candidate selection has the cleanest operational motivation across the four domains.

### Why methane Stage 2 differs from solar/substation/agriculture Stage 2

ADR-0008 §"Why methane real-data adoption is uniquely constrained" carries forward:

- **OGI / TDLAS / hyperspectral are three separate sensor types** with three separate adoption paths. Solar/substation/agriculture each have one canonical head; methane has three. Stage 2 must specify which.
- **This ADR scopes to hyperspectral only** — OGI is rule-based + procedurally-trained per ADR-0010 Option (c) (0.1.0-candidate; no real-data corpus yet); TDLAS is 0.1.0-scaffold with the 75th-follow-up contract gap. Both are out of scope here.
- **NASA Earth Science Data Policy + CC0 lineage** (per ADR-0011's 53rd-follow-up three-source verification) means most Stage 2 hyperspectral candidates have favorable license posture relative to substation or per-tenant agriculture.
- **EPA / OOOOb gas-monitoring regulatory framing is per-deployment**, not per-corpus. Stage 2 corpus selection is operationally driven (geographic + instrument coverage), not regulatory.

### What advancing past California requires

To extend the head's operational scope, a Stage 2 corpus must provide AT LEAST ONE of:

A. **Other-geographic-region coverage** — methane plume data from non-California regions (Permian Basin, Bakken, Eagle Ford, North African gas fields, Russia, Turkmenistan, etc.).

B. **Other-instrument coverage** — methane retrievals from non-AVIRIS-NG instruments (EMIT satellite, MethaneSAT, GHGSat, AVIRIS-Classic, ENMAP, PRISMA, etc.). Sensitivity-profile differences are the dominant gap per the 57th-follow-up's "AVIRIS-NG matched-filter at ~3-10m resolution vs EMIT retrieval at 60m" analysis.

C. **Held-out-customer-site evaluation** — per-tenant LDAR-operator-collected data from operational sites DIFFERENT from any public corpus. This is what gates `-shadow` advancement.

Ideally a single corpus delivers multiple axes. In practice (per ADR-0008's documented landscape): most hyperspectral methane corpora are either NASA/JPL-published (lean CC0) or commercial-by-default (GHGSat). Per-tenant LDAR data is the realistic path to (C).

---

## Decision

**TO BE MADE — this ADR documents Stage 2 candidate options and selection criteria. The selection itself awaits operator IT lead onboarding, platform owner cost approval, per-tenant counsel review (where LDAR-operator-sourced), and compliance sign-off.**

### Candidate dataset roster (Stage 2 hyperspectral; 2026-06-07 snapshot)

| # | Source | Geographic / instrument scope | License (snapshot) | Gap closure | Verification status |
|---|---|---|---|---|---|
| 1 | **AVIRIS-NG California (Stage 1, existing)** | California 2016-2017 / AVIRIS-NG airborne | CC0 (verified verbatim 2026-05-25 per ADR-0011) | None — Stage 1 baseline | ✓ Verified at Stage 1 |
| 2 | **NASA EMIT V002 (currently held-out eval source)** | Global satellite scope / EMIT ISS-mounted | CC0 / NASA Earth Science Data Policy default (presumed analogous to AVIRIS-NG); DOI `10.5067/EMIT/EMITL2BCH4PLM.002` | A + B — promotes the existing held-out eval source to training corpus | ⚠ Re-verify license posture; 57th follow-up confirmed access mechanism but not training-redistribution license terms |
| 3 | **AVIRIS-Classic earlier mission data** (1992-2015 NASA JPL AVIRIS predecessor instrument) | Multiple-region historical airborne / different retrieval sensitivity | CC0 / NASA presumed analog | A + B — different instrument sensitivity than AVIRIS-NG | ⚠ Per-deployment verification required; ORNL DAAC distribution status TBD |
| 4 | **MethaneSAT** (EDF satellite, launched March 2024) | Global satellite / MethaneSAT instrument; lower spatial res than AVIRIS-NG, higher revisit cadence | TBD — EDF's data-sharing policy may be CC-BY or per-engagement; not yet verified | A + B — different orbit + retrieval | ⚠ EDF data-policy direct verification required; ADR-0008 listed MethaneSAT as "post-2024 launch" candidate |
| 5 | **GHGSat commercial high-resolution methane** | Global commercial; ~25m satellite resolution | Commercial subscription; per-engagement license | A + B — but commercial-only-by-default; subscription cost | ⚠ Per-engagement GHGSat contact; subscription cost depends on usage |
| 6 | **Per-tenant operator-collected LDAR data** (OGI / hyperspectral / fixed-sensor) | Per-tenant; depends on operator's fleet | Per-tenant proprietary; DPA addendum + commercial NDA | A + B + **C (held-out-site)** | Per-tenant — DPA addendum at deployment time |
| 7 | **Stanford METEC controlled-release (post-restructure)** | Controlled-release facility (NM, Colorado); multiple instruments + sensor configurations | Per-engagement with Stanford EFI / METEC director | A — controlled-release ground-truth; instrument-agnostic | ⚠ The original ADR-0009 selected METEC and was WITHDRAWN per the 47th follow-up because the public release was ground-truth-only (no imagery). RE-EVALUATE only if post-restructure release includes imagery — operator-side check needed |

### Selection criteria (Stage 2-specific)

A Stage 2 candidate is ADOPTABLE if it satisfies ALL of:

1. **License explicit on host page** (per ADR-0008 §Criterion 3).
2. **Phase A file-format inspection passes** (per ADR-0011 §Step 1; Stanford withdrawal precedent encoded as platform discipline). **Particularly important for Candidate 7** — Stanford METEC was the previous Stage 1 selection that was withdrawn; Phase A inspection is the gate.
3. **Working agreement #4 (model_version + CRS recorded)** preservable through adaptation.
4. **Compliance agent sign-off** on IP framework §4.2 row.
5. **Operator IT lead** completes supplier-relationships §4.1 onboarding.

**Additional methane-specific criteria**:

6a. **Column-density retrieval available** (ppm·m or mol/m² per pixel) — NOT just visual plume imagery. The CNN consumes column density.
6b. **Spatial resolution documented + matched to head's training distribution** — AVIRIS-NG trained at ~3-10m. EMIT at 60m is a known mismatch (57th-follow-up evidence). Adoption decisions should explicitly characterize the resolution gap.
6c. **Threshold for binary-mask synthesis explicitly documented** — the AVIRIS-NG adapter used 200 ppm·m per the adapter's `_synthesise_mask`. Stage 2 corpora may use different retrieval algorithms with different noise floors; threshold selection is a per-corpus adapter parameter.
6d. **NASA Earth Science Data Policy attribution preserved** (per the 53rd-follow-up three-source verification discipline) where the corpus is NASA-distributed.

**Additional held-out-customer-site criteria (for Candidate 6 + paired adoptions)**:

6e. **Source distribution distinct from any public training corpus**. Candidate 6 satisfies by construction. Paired adoption of two of Candidates 1-5/7 satisfies if the second is held out from training.

### Integration plan (if a candidate is selected)

Mirrors ADR-0011 + ADR-0013 + ADR-0014:

1. **Phase A inspection**: operator IT lead fetches dataset metadata + license verbatim. **For Candidate 7 (Stanford METEC re-evaluation)**: explicitly verify the post-restructure release includes IMAGERY, not just ground-truth — the 47th-follow-up withdrawal precedent must not repeat.
2. **License + IP framework §4.2 row update**: compliance agent updates with verbatim license + attribution.
3. **Adapter authoring**: mirror `scripts/adapt_aviris_ng_california_to_npz.py` (the v2-with-positive-preserving-sampling adapter per the 56th-follow-up). Adapter v1's stride-32 1.1M-tile output is the cautionary precedent.
4. **Adapter discipline lessons carried forward**:
   - NASA EDL bearer-token + manual hop-by-hop redirect pattern (per memory `nasa_earthdata_auth_pattern`) for any NASA-distributed corpus (Candidates 2, 3).
   - Phase A inspection BEFORE bulk download per memory `phase_a_inspection_discipline`.
   - Threshold selection (200 ppm·m or equivalent) carried into MANIFEST.json per the 68th-follow-up M4 lesson — every load-bearing adapter parameter must be in MANIFEST.
   - Adapter constants imported by SYMBOL not VALUE (M2 lesson) — eval scripts must import threshold + sigma + tile_hw from adapter.
5. **Trainer authoring**: mirror `scripts/train_methane_hyperspectral_aviris_ng_california.py`. Per the 68th-follow-up M1 fix, baseline trainer must track best-epoch state explicitly (not return last-epoch and lie about it via filename). Per the 65th + 67th C1 lesson, diagnostic ckpts under `*-diagnostic-*.pt` not `*-candidate-*.pt`.
6. **`detect.py` wiring**: per the 70th-follow-up Critical fix, the orchestrator calls `HyperspectralPlumeDetectorNeural.from_pretrained()`. Stage 2 likely updates the canonical checkpoint path; orchestrator's `_construct_head` unchanged unless a NEW head class lands.
7. **Smoke test extension**: `scripts/smoke_test_detect_e2e.py` covers methane hyperspectral. Stage 2 adoption may add per-instrument smoke tests if multiple instruments are wired (e.g., EMIT-specific dispatch path).
8. **Candidate-promotion checklist**: every section satisfied per `docs/templates/candidate-promotion-checklist.md`. Reviewer agent run; output preserved at `docs/reviews/methane-promotion-review-<DATE>.md`.
9. **Audit-doc follow-up**: per the per-follow-up template.
10. **`_version.py` registry update**: 0.2.0 → 0.3.0 per stage progression conventions.

### Promotion to `-shadow` (out of scope for this ADR)

Same constraint as ADR-0013 + ADR-0014. **Advancement to `-shadow` requires held-out-customer-site evaluation**, achievable via Candidate 6 OR paired adoption of two of Candidates 1-5/7.

The 57th-follow-up's EMIT cross-instrument eval is INSUFFICIENT for `-shadow` — EMIT is the same satellite-level distribution NASA-published (still a "public corpus" not a customer-site). Stage 2 adoption of EMIT as a training corpus would close the cross-instrument gap but does not satisfy the customer-site rule. Candidate 6 remains the long-term path to `-shadow`.

---

## Consequences

### Positive

- **Geographic + instrument coverage gap closes** if Candidate 2 (EMIT) or Candidate 3 (AVIRIS-Classic) ships — single-state training extends to multi-region/multi-instrument.
- **Cross-instrument generalization improves** — the 57th-follow-up F1=0.62 cross-instrument is the floor a Stage 2 multi-instrument-trained head would lift.
- **Workstream B framework parity reaches 3-of-3** (substation ADR-0013 + agriculture ADR-0014 + methane ADR-0015 today). Solar already has its Stage 2 framework via ADR-0012. **All four domains now have parallel framework + selection ADR structure** — closing the structural-inconsistency observation from ADR-0012's honest scope statement.
- **Stanford METEC re-evaluation path is documented**, addressing the 47th-follow-up's WITHDRAWN ADR-0009 with an explicit re-engagement criterion (post-restructure release must include imagery).

### Negative

- **EMIT license posture not verified for training-redistribution**. The 57th-follow-up confirmed EMIT V002 ACCESS via NASA Earthdata but didn't verify the license posture for TRAINING-REDISTRIBUTION. If EMIT is NASA Earth Science Data Policy default → CC0 → adoptable; if it carries a custom license restricting training use → blocked. Per-deployment verification mandatory.
- **MethaneSAT data-policy is unknown** as of this ADR. EDF launched MethaneSAT in March 2024 but the public data-sharing policy may still be in flux.
- **GHGSat is commercial-only by default**. Candidate 5 requires per-engagement subscription cost. Likely deferred behind Candidates 2-4 + 6.
- **AVIRIS-Classic distribution status is uncertain** — earlier-mission data may live in ORNL DAAC or a separate JPL distribution channel; per-deployment verification required.
- **Stanford METEC was withdrawn once** — re-evaluation requires explicit Phase A confirmation the new release includes imagery. Recurrent-withdrawal risk if the re-evaluation isn't disciplined.

### Mitigating actions

- **Start with Candidate 2 (EMIT V002 as training corpus)** as the most-actionable first-pass. The platform already has access (57th-follow-up); only license-for-training verification + adapter authoring required. Cross-instrument gap closes directly (the held-out F1=0.62 BECOMES the in-distribution baseline post-adoption).
- **Treat Candidate 6 as the long-term anchor** — same as ADR-0013/0014. Per-tenant LDAR data is the genuine path to `-shadow`.
- **Candidate 3 (AVIRIS-Classic) is the second-pass** if Candidate 2 license-for-training falls through — same NASA distribution channel, different mission generation.
- **Candidate 7 (Stanford METEC re-evaluation) is deferred until post-restructure imagery release is confirmed**. The 47th-follow-up withdrawal discipline applies — Phase A inspection gate is non-negotiable.

---

## Alternatives considered

### A. Stay at Stage 1 California-only; document the cross-instrument F1 gap as permanent

**Rejected**. Cross-instrument F1=0.62 vs in-distribution F1=0.99 is too large a gap to permanently codify. Stage 2 forward-looking work targets the gap.

### B. Skip framework ADR; jump to a specific selection ADR for EMIT adoption

**Rejected**. Same framework-then-selection discipline as ADR-0013 + ADR-0014. The 4-domain framework parity that this ADR completes is itself a value (closing ADR-0012's structural-inconsistency observation).

### C. Author Stage 2 frameworks for OGI + TDLAS in this ADR

**Rejected**. OGI and TDLAS are separate sensor types with their own adoption paths. OGI is at 0.1.0-candidate (synthetic-trained per ADR-0010 Option (c)); TDLAS is at 0.1.0-scaffold with the 75th-follow-up contract gap. Each warrants its own framework ADR when adoption is operationally motivated. This ADR scopes to hyperspectral only.

### D. Adopt Candidate 4 (MethaneSAT) before NASA-published candidates

**Rejected for today**. MethaneSAT data-policy verification is more uncertain than NASA Candidates 2-3. Risk-adjusted ordering puts NASA candidates first.

### E. Wait for EPA's OOOOb-related corpus to emerge

**Rejected**. EPA OOOOb is a regulatory framework, not a corpus. The methane regulatory landscape (Inflation Reduction Act's methane fee, EPA OOOOb subpart, ICAO global treaty) drives commercial-monitoring demand but doesn't produce a centralized training corpus. Stage 2 is independent of the regulatory cycle.

---

## Verification

After Stage 2 adoption lands:

1. **Importability**: `python -c "from ml.inference.oil_gas.methane import detect, MethaneDetection, MODEL_VERSION_REGISTRY"` succeeds.
2. **Candidate-promotion checklist**: every section satisfied. Reviewer agent run; output at `docs/reviews/methane-promotion-review-<DATE>.md`.
3. **Smoke test**: `python scripts/smoke_test_detect_e2e.py` produces `SILENT_EXC (candidate): 0` for methane hyperspectral. If multi-instrument dispatch lands, per-instrument smoke tests added.
4. **Model card refresh**: Stage 2 section above the historical Stage 1; new per-instrument metrics + honest scope. The 57th-follow-up EMIT held-out remains as the cross-instrument reference even after Stage 2.
5. **IP framework §4.2 update**: new row(s) per candidate adopted.
6. **Audit-doc follow-up entry**: per template.
7. **`_version.py` registry update**: per stage progression.
8. **ADR-0011 cross-reference update**: gains a "Status: superseded for multi-region/multi-instrument scope by ADR-0015's selected candidate(s)" cross-reference.

---

## Cross-references

- ADR-0008: methane framework (multi-head; original 6-candidate roster).
- ADR-0010: methane hyperspectral architecture decision (per-pixel CNN; ~130K params).
- ADR-0011: methane hyperspectral Stage 1 (AVIRIS-NG California; supersedes WITHDRAWN ADR-0009).
- ADR-0012: solar Stage 2 framework (precedent for retroactive framework structural completion).
- ADR-0013: substation Stage 2 framework (one-ADR-per-day cadence precedent, day 1).
- ADR-0014: agriculture Stage 2 framework (one-ADR-per-day cadence precedent, day 2).
- 47th-follow-up: ADR-0009 Stanford withdrawal (the discipline lesson for Candidate 7 re-evaluation).
- 53rd-follow-up: NASA Earth Science Data Policy three-source verification (Candidate 2 + 3 license-posture template).
- 57th-follow-up: EMIT V002 cross-instrument held-out (the operational gap this ADR targets).
- 68th-follow-up: methane retroactive review (M1 baseline best-epoch tracking + M2 documentation accuracy + M4 param-count fix lessons carried into the integration plan).
- 75th-follow-up: TDLAS scaffold gap (explicitly NOT addressed by this ADR; separate sensor type).
- 76th-follow-up scorecard: identifies this as the third workstream-B priority.

---

## Honest scope reminder

**This ADR is a framework, not a selection. It is the discipline framework for forward-looking methane hyperspectral Stage 2 work, not a commitment to any specific candidate.**

**The current `hyperspectral_plume_detector-0.2.0-candidate` stays at `-candidate` regardless of this ADR.** Stage 2 adoption advances toward `-shadow` but does not bypass cv-ml's held-out-customer-site requirement.

**Workstream B framework parity reaches 3-of-3 today** (substation 0013 + agriculture 0014 + methane 0015). Solar already has 0012. All four domains now have parallel framework + selection ADR structure — closing the structural-inconsistency observation from ADR-0012's honest scope statement.

**No code changes, no registry changes, no metric shifts in this commit.** The ADR is the deliverable. No 77th-or-equivalent audit-doc follow-up — same discipline as ADR-0013/0014 (avoid audit-doc-as-work-product anti-pattern).

**Methane Stage 2 scope EXCLUDES OGI + TDLAS** — those are separate sensor types with separate adoption paths and would warrant their own framework ADRs at the time their adoption is operationally motivated. TDLAS in particular carries the 75th-follow-up scaffold-gap that future TDLAS adoption work must address as part of promotion.
