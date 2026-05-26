# ADR-0020: Methane OGI Stage 1 — candidate framework

- **Status**: Proposed
- **Date**: 2026-06-18
- **Domain**: Oil & gas methane — `ml/inference/oil_gas/methane/models/ogi_plume_unet.py` + `ogi_plume_unet-0.1.0-candidate` (current registry, synthetic-only per 2026-06-15 convention recognition) + `ml/cards/oil_gas/methane/ogi_plume_unet.md`
- **Decision-makers**: Platform owner; cv-ml agent (head + adapter design; temporal-stack format reconciliation); thermography agent (OGI camera calibration anchor; FLIR / Workswell vendor-format expertise); compliance agent (training-data IP + per-engagement licensing); operator IT lead (per-deployment + per-tenant DPA execution).

## Honest scope statement — read first

This ADR is the **OGI Stage 1 framework** — the first-REAL-data adoption framework for the methane OGI sensor type. It is parallel to:

- ADR-0019 (methane TDLAS Stage 1 framework; same-day-paired with this ADR)
- ADR-0011 (methane hyperspectral Stage 1 selection; AVIRIS-NG)
- ADR-0008 (broad methane multi-head framework covering OGI + TDLAS + hyperspectral conceptually)

**Important distinction from ADR-0019**: OGI is at `0.1.0-candidate` synthetic-only, NOT `0.1.0-scaffold`. Per the 2026-06-15 candidate-promotion-checklist `§Documentation` amendment (commit `95ac144f`), the synthetic-only-`-candidate` convention is a recognized stage: the head IS trained and produces real outputs, but the training data is procedurally-generated synthetic OGI plume tiles (per `scripts/generate_methane_ogi_synthetic_dataset.py`). The `0.1.0-candidate` model card carries the data-origin caveat.

**Advancement from `0.1.0-candidate` (synthetic-only) to `0.2.0-candidate` (real-data Stage 1) is the workstream this ADR-0020 frames.** Two routes:

- **Route A — fine-tune the existing synthetic candidate** on real OGI imagery + ground truth.
- **Route B — train from scratch** on real OGI imagery, discarding the synthetic candidate as a starting point.

The selection ADR (downstream) picks A or B based on what the chosen Stage 1 corpus supports.

This ADR enumerates Stage 1 candidates + selection criteria + integration plan; **it does NOT make a selection**. Per the framework-vs-selection discipline (ADR-0008 → ADR-0011; ADR-0013 → ADR-0017; ADR-0014 → ADR-0018; ADR-0015 → ADR-0016; ADR-0019 deferred), the selection requires:

1. Operator IT lead onboarding the chosen vendor / source per `compliance/frameworks/supplier_relationships.md` §4.1.
2. Platform owner sign-off on cost + integration roadmap.
3. Per-tenant counsel review (where utility-tenant data is the candidate).
4. Compliance agent sign-off on the IP framework §4.2 row.

**The OGI head stays at `0.1.0-candidate` (synthetic-only) regardless of this ADR.** No code changes. No registry changes.

The 47th-follow-up Stanford withdrawal precedent applies here too — but **structurally differently than for hyperspectral or TDLAS**:

- For hyperspectral: METEC ground-truth-only ship was the BLOCKER (no satellite imagery for cross-instrument training).
- For TDLAS: METEC ground-truth-only ship MAY BE THE DATA (per-point measurements ARE the modality).
- For OGI: METEC controlled-release events MAY ship video clips alongside ground-truth (FLIR cameras are a common multi-instrument deployment at controlled-release facilities). The Phase A re-evaluation gate for OGI is structurally promising — IF the post-restructure METEC release includes the FLIR video deliverable, it's a high-quality candidate.

## Context

### Current OGI state

Per `ml/inference/oil_gas/methane/_version.py`:

```python
"ogi": ModelVersion("ogi_plume_unet", "0.1.0", "candidate"),
```

With the comment block explicitly noting: *"Trained on synthetic OGI plume tiles (see `scripts/generate_methane_ogi_synthetic_dataset.py`); not yet validated against real controlled-release data. Temporal-attention block was exercised at T=1 only, so its attention weights have not been meaningfully trained."*

Per `ml/inference/oil_gas/methane/models/ogi_plume_unet.py`:

- 4-stage U-Net encoder/decoder with temporal-attention bottleneck (`nn.MultiheadAttention` over T).
- `forward` accepts `(B, T, 1, H, W)` (full temporal stack) OR `(B, 1, H, W)` (single MIP/composite frame).
- H and W must be multiples of 16.
- Output: `{"mask_logits": (B,1,H,W), "confidence": (B,1,H,W)}` sigmoid-activated confidence.
- Per the 2026-06-15 convention: `from_pretrained` returns the synthetic-trained weights (not `NotImplementedError`); the model card carries the data-origin caveat.

Per `thermography/extract/methane/contract.py`:

- `MethaneExtraction.sensor_type ∈ {"ogi", "tdlas", "hyperspectral"}`
- `ALLOWED_UNITS["ogi"] = ("normalized_radiance", "linear")` (approximate; verify at adoption time)
- `data: Any` — OGI data shape SHOULD be `(T, H, W)` ndarray (temporal stack) or `(H, W)` (single composite frame).

Per the methane orchestrator: OGI dispatch path is wired (per the 70th-follow-up + the 2026-06-15 convention's recognition that OGI is at real-`-candidate`). No contract-gap analog to TDLAS's 77th-follow-up issue — predict() consumes ndarray + orchestrator passes ndarray.

### Why Stage 1 OGI matters now (2026-06-18)

Three triggers:

1. **ADR-0019's same-day pairing**: ADR-0019 framed methane TDLAS Stage 1. The third methane sensor type (OGI) is structurally analogous to the TDLAS case — synthetic-only training is the current ceiling; real-data Stage 1 is the natural next step. The two paired ADRs cover the two methane sensor types that have not yet reached real-data Stage 1.
2. **Solar Stage 2 honest-negative precedent (64th + 5th honesty pattern)**: synthetic-trained heads can fall into known false-confidence patterns. The OGI synthetic candidate's *"temporal-attention block was exercised at T=1 only, so its attention weights have not been meaningfully trained"* note in `_version.py` is the OGI-specific version of this same risk — real-data Stage 1 would either (Route A) fine-tune the attention block on real T>1 sequences or (Route B) re-train from scratch.
3. **ADR-0014 / ADR-0018 framework-vs-selection discipline application**: agriculture's deferred selection demonstrated the cost of attempting selection-without-framework-clarity. The OGI Stage 1 framework should land BEFORE any specific OGI corpus is operator-selected, so the selection process has the framework rigor in place.

### Why OGI Stage 1 is structurally different from hyperspectral + TDLAS Stage 1

ADR-0011 framed hyperspectral Stage 1 around per-pixel raster matched-filter outputs. ADR-0019 framed TDLAS Stage 1 around per-point measurements. OGI produces VIDEO — temporal stacks of 2-D images in a narrow IR wavelength band (typically 3.2-3.5 µm for methane absorption).

Structural differences from both prior frameworks:

- **Data shape**: temporal video stacks `(T, H, W)` vs per-pixel raster (hyperspectral) vs per-point measurements (TDLAS). The OGI head's `forward` signature ALREADY accepts this shape — adapter discipline focuses on video format ingestion + per-frame extraction + temporal stacking.
- **Vendor-format complexity**: FLIR `.seq` / `.csq` files; Workswell Wiris `.wsq` / `.h264` + metadata sidecars; Teledyne FLIR `.fff` per-frame radiometric. **Phase A inspection will need to verify file-format readability per vendor** — analogous to but more complex than the EMIT V002 Phase A (NetCDF-4 vs COG vs binary FLIR).
- **Plume-vs-background discrimination**: hyperspectral uses spectral signature; TDLAS uses concentration threshold; OGI uses temporal fluctuation patterns — plumes appear as moving regions of differential absorption against static background. **Temporal context is essential** — single-frame OGI is far less discriminative than temporal stacks.
- **License posture**: like TDLAS, OGI has FEWER public corpora than hyperspectral. Commercial vendor reference clips dominate (FLIR / Workswell / Teledyne). Open academic publications + per-tenant operator survey footage are the realistic public-domain pathways.
- **Phase A inspection criteria** differ AGAIN: per-vendor file format readability (rasterio + opencv + per-vendor SDK considerations); per-frame radiometric calibration; temporal sampling rate (typically 30 fps for FLIR); ground-truth timing alignment to release events.

### What "advancing past synthetic-only `-candidate`" requires

To move OGI to a real-data `0.2.0-candidate`, a Stage 1 corpus must provide ALL of:

A. **Temporal video stacks** in OGI wavelength (3.2-3.5 µm for methane) with per-frame timestamps + camera pose metadata.

B. **Per-clip plume vs background ground-truth labels** — either by controlled-release event timing (METEC pattern) OR by post-survey LDAR confirmation (operator returned + verified leak source).

C. **Held-out-site validation possibility** — per the cv-ml hard rule. Either the corpus spans multiple sites OR a per-tenant data source provides held-out at deployment time.

D. **Vendor-format readability** — Phase A inspection must verify the chosen format opens with platform-available tooling (rasterio for COG sequences; opencv for `.mp4`-wrapped; vendor-SDK-only formats require either operator-side SDK access OR vendor cooperation OR pre-conversion).

E. **Per-frame radiometric calibration metadata** OR sidecar — needed for emissivity / temperature / ppm·m derivation. Lower-priority than for thermal substation (NETA gates); for plume DETECTION (not severity), normalized radiance suffices.

### Route A vs Route B — explicit choice for the selection ADR

The selection ADR (ADR-0021 or later) MUST explicitly pick:

**Route A — fine-tune the existing synthetic candidate**:

- Pros: preserves the 0.1.0-candidate as a starting point; the U-Net + temporal-attention architecture is already in place; faster path to real-data candidate.
- Cons: the synthetic candidate's *"temporal-attention exercised at T=1 only"* caveat (from `_version.py`) means the attention block enters fine-tuning with effectively-random weights — fine-tuning may not converge the attention block to meaningful patterns on a small real-data corpus.
- Discipline implication: model card MUST document the fine-tuning lineage; the synthetic candidate's caveat propagates into the real-data candidate's "Training-data caveat" section.

**Route B — train from scratch on real OGI imagery**:

- Pros: avoids the synthetic-pretraining-induces-spurious-pattern risk (Solar Stage 2 honest-negative analog); the attention block trains on real temporal patterns from the start.
- Cons: discards the existing synthetic candidate (it becomes a historical artifact); requires more training data + compute; if the real-data corpus is small, from-scratch may produce a worse model than fine-tuning.
- Discipline implication: synthetic candidate stays as `0.1.0-candidate-historical` in the registry OR is retired; selection ADR picks.

**Decision criterion for Route A vs B**: corpus size. If the Stage 1 corpus is small (<1000 clips), Route A is safer. If large (>5000 clips), Route B is preferred. If medium, the selection ADR can pilot both + pick the higher-F1 result.

---

## Decision

**TO BE MADE — this ADR documents candidate options + selection criteria. The selection itself awaits operator IT lead onboarding, platform owner cost approval, per-tenant counsel review (where utility-sourced), and compliance sign-off.**

### Candidate dataset roster (2026-06-18 snapshot, NOT autonomously verified per-candidate)

| # | Source | Modality | License (snapshot, NOT re-verified today) | Gap closure | Phase A status |
|---|---|---|---|---|---|
| 1 | **Stanford METEC controlled-release** (per 47th-follow-up withdrawal precedent + ADR-0019 Cand 1 pairing) | Multi-instrument deployment; FLIR OGI cameras commonly co-deployed at release events | Per-engagement with Stanford EFI / METEC director | A + B + C if multiple sites | **Phase A re-evaluation gate per 47th-follow-up — STRUCTURALLY PROMISING for OGI**. Confirm whether the post-restructure release includes FLIR video deliverable. If yes → strong Candidate 1 (paired with TDLAS adoption via ADR-0019). |
| 2 | **NIST Methane Reference Tests** (controlled mass-flow testbeds) | Multi-instrument observations potentially OGI-camera-instrumented | Per-engagement; US-government / NIST data typically public-domain | A + B + C | ⚠ NOT verified; operator IT lead must check NIST methane-reference-test publication channel for OGI imagery (may be hyperspectral / TDLAS only) |
| 3 | **Academic publication-accompanying OGI datasets** (e.g., Wang & Brandt 2024 Stanford OGI imaging; FLIR community publications; Picard et al. methane-imaging papers) | Per-paper; CC-BY common in academic publishing | Per-paper terms | A + B; C variable | ⚠ NOT verified; per-paper outreach + per-paper Phase A required |
| 4 | **Commercial OGI vendor reference clips** (FLIR GF300 / GF77 / FLIR Si124 demonstration footage; Workswell Wiris reference; Teledyne FLIR reference library) | Per-vendor; typically commercial-license-only OR EULA-restricted to demo use | Per-engagement commercial agreement | A + B + sometimes C — vendor reference is high-quality but small + EULA-restricted | ⚠ NOT verified; commercial subscription / vendor demo cost gates this candidate; EULA may prohibit training use |
| 5 | **EDF MethaneAIR / MethaneSAT public releases** (Environmental Defense Fund; some imagery has been public-release per their satellite mission) | Per-EDF; CC-BY-NC or CC-BY commonly | A — likely (satellite OGI not airborne); B + C variable | ⚠ NOT verified; EDF MethaneAIR is satellite-platform (not airborne drone-mounted), so corpus may not match the platform's drone-OGI scope. Possibly useful for representation-learning pretraining; not direct Stage 1 fine-tune. |
| 6 | **Per-tenant operator-collected OGI survey footage** (same as ADR-0011/0013/0014/0015/0019 Candidate 6 pattern) | Per-tenant proprietary | Per-tenant proprietary; DPA addendum flow-through | A + B + **C (held-out-site)** | Per-tenant — DPA addendum at deployment time |
| 7 | **Continued synthetic augmentation** — extension of `scripts/generate_methane_ogi_synthetic_dataset.py` | Procedurally-generated OGI-style temporal stacks + plume movement patterns | Platform-owner copyright | A (synthetic) — NOT C | Generator-bounded; per the 2026-06-15 synthetic-only-`-candidate` convention recognition, an EXTENSION of the synthetic corpus would stay at `0.1.X-candidate` (NOT `0.2.0-candidate`). Fallback only if Candidates 1-6 all stall. |

### Selection criteria

A Stage 1 candidate is ADOPTABLE if it satisfies ALL of:

1. **License explicit on host page** (per ADR-0008 §Criterion 3). WebFetch-verified verbatim license text must be quotable.
2. **Phase A file-format inspection passes** (per `docs/templates/phase-a-inspection-checklist.md` 78th-follow-up). **Particularly important for vendor formats** (FLIR `.seq`, Workswell `.wsq`, Teledyne `.fff`) — readability with platform tooling MUST be confirmed during Phase A.
3. **Temporal video stacks with per-frame timestamps**.
4. **Operator-confirmed ground-truth labels** — controlled-release event timing OR post-survey LDAR confirmation.
5. **Compliance agent sign-off** on the IP framework §4.2 row.
6. **Operator IT lead** completes supplier-relationships §4.1 onboarding.

**Additional Route-A-vs-B criterion**:

7. **Selection ADR (downstream) explicitly picks Route A or B** based on the chosen corpus's size + temporal-sequence richness. Defaulting is not an option.

### Integration plan (if a candidate is selected)

Mirrors ADR-0011 + ADR-0016 with OGI-specific differences:

1. **Phase A inspection** per `docs/templates/phase-a-inspection-checklist.md`. **For Candidate 1 specifically**: re-verify whether the post-restructure METEC release ships FLIR video deliverable. For Candidate 4: verify EULA permits training use (commonly restricted; may block vendor reference paths entirely).
2. **License + IP framework §4.2 row addition** — compliance agent commits new row at adoption time.
3. **Route A vs B decision** — selection ADR explicitly picks. This decision is BINDING; it propagates into the trainer + the synthetic-candidate's registry treatment (preserve as historical OR retire).
4. **Adapter authoring** — `scripts/adapt_<corpus>_ogi_to_<format>.py`. Likely outputs npz or h5 stacks at `(T, H, W)` shape; matches the head's `forward` input expectation. Per-clip metadata: timestamps, camera pose, ground-truth label (release-event-active / release-event-off / unlabeled).
5. **Trainer authoring** — `scripts/train_methane_ogi_<corpus>.py`. If Route A: starts from `ogi_plume_unet-0.1.0-candidate.pt`; if Route B: trains from scratch. Loss: focal-Tversky on per-pixel mask (analogous to hyperspectral trainer per ADR-0010 / ADR-0016).
6. **Promotion criteria** — per the 67th-follow-up + ADR-0016 three-tier pattern:
   - F1 ≥ 0.80 + reachable_buckets ≥ 3 → `0.2.0-candidate` (real-data Stage 1)
   - F1 ∈ [0.65, 0.80) → `0.2.0a-diagnostic_a` (honest-negative retention; documented caveat)
   - F1 < 0.65 → `0.2.0b-diagnostic_b_withdrawal` (Stage 1 attempt failed; framework + candidate selection both stay valid; selection ADR's "Status: Proposed" → "Status: Withdrawn"; framework ADR stays open for next attempt)
7. **`detect.py` wiring** — already in place; OGI dispatch path consumes `forward()` output (`mask_logits` + `confidence`) and produces `MethaneDetection` records. Verify post-adoption.
8. **Smoke test extension** — `scripts/smoke_test_detect_e2e.py` already covers methane OGI per the 75th-follow-up extended coverage. Post-adoption: should produce `PASS` (zero silent exceptions).
9. **Candidate-promotion checklist** — every section satisfied per `docs/templates/candidate-promotion-checklist.md`. Reviewer agent run; output archived per the 2026-06-15 dual-path convention.
10. **Audit-doc follow-up** — documents the adoption per the per-follow-up template; OR (per the post-78 cadence shift) as a standalone artifact under `docs/compliance/` if that pattern is preferred at the time.
11. **`_version.py` registry update** — `0.1.0-candidate` (synthetic-only) → `0.2.0-candidate` (real-data). The comment block at the OGI row MUST be updated to reflect the real-data lineage.

### Promotion to `-shadow` (out of scope for this ADR)

Same constraint as ADR-0011/0016/0019. **Advancement to `-shadow` requires held-out-customer-site evaluation** per the cv-ml hard rule. Candidate 6 (per-tenant) is the long-term path. Candidate 1 (METEC) controlled-release CAN provide cross-site held-out if multiple release sites are in the corpus — to be verified at Phase A.

---

## Consequences

### Positive

- **All three methane sensor types reach Stage 1 framework parity** post-this-commit: hyperspectral has ADR-0008 + ADR-0011; TDLAS has ADR-0019 (this ADR's pair); OGI has ADR-0020 (this one). The methane domain's framework-discipline-layer is complete.
- **Synthetic-only `0.1.0-candidate` honesty preserved**: the synthetic candidate is explicitly framed as a starting-point-only, not as a "Stage 1 advancement" claim — the 2026-06-15 convention is honored.
- **Route-A-vs-B explicit decision** prevents the silent-defaulting pattern that could produce a worse model than the synthetic candidate without anyone noticing.
- **47th-follow-up Stanford withdrawal precedent revisited** for the third time (hyperspectral / TDLAS / OGI) — establishes the pattern that the same external corpus produces different verdict per sensor type.

### Negative

- **OGI public corpora are scarce** — comparable to TDLAS, less so than hyperspectral. Realistic adoption likely requires per-tenant (Candidate 6) outreach OR commercial vendor cooperation (Candidate 4 EULA gate).
- **Vendor-format complexity** introduces real Phase A risk — FLIR `.seq` / `.csq` parsing requires either FLIR SDK access OR the open-source `fnv_class` / equivalent reverse-engineered parser. Adoption-time format work is non-trivial.
- **Route A vs B decision risks**:
  - Route A may inherit the *"temporal-attention exercised at T=1 only"* caveat — fine-tuning the attention block on a small real-data corpus may not converge meaningfully.
  - Route B discards the synthetic candidate's training-time investment — if the real-data corpus is small, the from-scratch result may underperform the synthetic-pretrained-fine-tuned model.
- **METEC re-evaluation risk** (shared with ADR-0019): if the post-restructure METEC release does NOT include FLIR video deliverable, Candidate 1 fails Phase A — and the framework needs to escalate to Candidates 2-6.

### Mitigating actions

- **Phase A inspection on Candidate 1 (METEC) is shared with ADR-0019** — single operator-side outreach can verify BOTH the TDLAS-readings deliverable AND the OGI-video deliverable in one Phase A pass. Cost-amortized across two Stage 1 framework ADRs.
- **Candidate 6 (per-tenant)** is the long-term anchor across all three methane sensor types. ADR-0020 explicitly notes per-tenant OGI survey footage is the most-realistic path to genuine `-shadow` advancement.
- **Vendor-format risk mitigation**: operator IT lead can pre-convert vendor formats to standard `.mp4` + per-frame radiometric `.npz` sidecars during data ingestion; downstream adapter consumes the standardized format. This is operator-side work; the platform's adapter design assumes standardized input.
- **Route A vs B safety check**: the selection ADR's pilot-both-pick-higher-F1 option (when corpus size is medium) is the cheapest insurance against picking wrong.

---

## Alternatives considered

### A. Stay at `0.1.0-candidate` (synthetic-only) permanently; treat OGI as the platform's "synthetic-only-forever" head

**Rejected**. Per the 2026-06-15 convention recognition, synthetic-only-`-candidate` is a recognized stage — but the convention explicitly notes it's a starting point, not a terminal state. The OGI head's *"temporal-attention exercised at T=1 only"* caveat in `_version.py` documents a real performance ceiling; staying at synthetic-only forever would freeze that ceiling.

### B. Skip framework ADR; jump straight to a specific selection ADR (e.g., "OGI Stage 1 = METEC + Route A")

**Rejected**. Same reason as ADR-0019: per the framework-vs-selection discipline (ADR-0008 → ADR-0011 supersession of withdrawn 0009), the framework ADR enumerates fallbacks BEFORE the selection commits to one.

### C. Author a SECOND OGI head (non-temporal CNN baseline)

**Deferred to selection ADR or later**. Per ADR-0010 the OGI head architecture is U-Net + temporal-attention; a non-temporal CNN baseline would be an architectural-revision ADR (ADR-0021 or later) IF the Route-A-or-B real-data results disappoint. **NOT a Stage 1 framework decision**.

### D. Combine ADR-0019 (TDLAS) + ADR-0020 (OGI) into a single methane-non-hyperspectral framework ADR

**Rejected**. The data shapes are too structurally different — per-point measurements (TDLAS) vs temporal video stacks (OGI) — to share a single framework ADR cleanly. Separate ADRs preserve per-sensor-type discipline + allow per-sensor-type Phase A criteria + allow per-sensor-type promotion-criteria differentiation. The trade-off cost: two same-day commits instead of one; acceptable per the platform's documentation density.

### E. Pivot to OGI Stage 2 framework instead

**Rejected for this ADR**. OGI's `-candidate` is synthetic-only per the 2026-06-15 convention; Stage 2 would presuppose a successful Stage 1 (real-data candidate). The discipline pattern is Stage 1 framework → Stage 1 selection → Stage 1 adoption → Stage 2 framework → etc. Stage 2 framework would be premature; ADR-0019's same-day pairing gives the framework-parity priority to OGI Stage 1.

---

## Verification

After Stage 1 adoption lands (commit shipping `ogi_plume_unet-0.2.0-candidate.pt`):

1. **Importability**: `python -c "from ml.inference.oil_gas.methane import detect, MethaneDetection, MODEL_VERSION_REGISTRY"` succeeds.
2. **Smoke test**: `python scripts/smoke_test_detect_e2e.py` produces OGI dispatch as `PASS` (zero silent exceptions).
3. **Candidate-promotion checklist** satisfied per `docs/templates/candidate-promotion-checklist.md`. Reviewer agent run; output archived per the 2026-06-15 dual-path convention.
4. **Model card refresh**: `ml/cards/oil_gas/methane/ogi_plume_unet.md` updated with the Stage 1 corpus + Route A/B decision + real-data metrics (per-pixel F1 + per-clip detection rate).
5. **IP framework §4.2 update**: new row added per candidate.
6. **`_version.py` registry update**: `0.1.0-candidate` (synthetic-only) → `0.2.0-candidate` (real-data Stage 1). Comment block updated to document the lineage.
7. **Audit-doc follow-up entry OR standalone artifact** documenting the adoption.

---

## Cross-references

- ADR-0008: methane multi-head framework — covers OGI + TDLAS + hyperspectral at the broadest level. This ADR is the OGI-specific Stage 1 framework analog.
- ADR-0009: methane hyperspectral Stage 1 selection (Stanford METEC; WITHDRAWN per 47th-follow-up). The structural-fitness reversal explained in §"Honest scope" hinges on the same Stanford precedent but with different per-sensor-type verdict.
- ADR-0010: methane head architecture decisions — the OGI head's U-Net + temporal-attention bottleneck is per ADR-0010 (b); the synthetic-only-`-candidate` framing is per ADR-0010 (c).
- ADR-0011: methane hyperspectral Stage 1 selection (AVIRIS-NG). Demonstrates a real-data Stage 1 adoption that successfully replaced a withdrawn predecessor.
- ADR-0015: methane hyperspectral Stage 2 framework — scope-excluded OGI + TDLAS, flagged this ADR-0020 work as forward-looking.
- ADR-0016: methane hyperspectral Stage 2 selection (EMIT V002; Proposed pending real authorization).
- ADR-0017 / ADR-0018: substation / agriculture Stage 2 deferred-selection ADRs — establish the deferred-selection-as-honest-substitute pattern that may apply to OGI Stage 1 selection IF Candidates 1-6 all stall.
- **ADR-0019: methane TDLAS Stage 1 framework — SAME-DAY PAIRED with this ADR**. Together, ADR-0019 + ADR-0020 cover the two methane sensor types that have not yet reached real-data Stage 1.
- 47th-follow-up: Stanford METEC ground-truth-only withdrawal precedent. This ADR is the third application of the precedent (after ADR-0019); the per-sensor-type verdict-differentiation pattern is now established across all three methane sensor types.
- 2026-06-15 candidate-promotion checklist §Documentation: synthetic-only-`-candidate` convention recognition — directly relevant to OGI's current `0.1.0-candidate` framing + the Route A path (preserves the synthetic lineage).
- 64th-follow-up + 5th honesty pattern: solar Stage 2 honest-negative + diagnostic retention. Relevant if OGI Stage 1 attempt produces F1 in the diagnostic_a range — the pattern is established.
- `docs/templates/phase-a-inspection-checklist.md` (78th-follow-up): the operational artifact future operator IT lead applies during Phase A. **For OGI, vendor-format readability is the highest-stakes gate per the file-format inspection criteria.**

---

## Honest scope reminder

**This ADR is a framework, not a selection.** Future operators MUST NOT cite this ADR as authorization for OGI Stage 1 adoption. The OGI head stays at `0.1.0-candidate` (synthetic-only) until a selection ADR (ADR-0021 or later) lands a positively-verified Phase A pass + a Route A/B decision.

**The 47th-follow-up Stanford withdrawal precedent applies here too** — but with the third per-sensor-type differentiation (this time: METEC FLIR video MAY be the data IF the post-restructure release includes it; Phase A re-verification at the moment of adoption is mandatory).

**The 2026-06-15 synthetic-only-`-candidate` convention is preserved**: the OGI head's `0.1.0-candidate` status is NOT downgraded by this ADR. It remains the platform's recognized synthetic-only candidate; real-data Stage 1 advancement (`0.2.0-candidate`) supersedes it at adoption time.

**ADR landscape post-this-commit**:

| ADR | Domain / Topic | Status |
|---|---|---|
| 0001-0012 | Pre-existing frameworks + selections + architecture decisions across 4 domains | various |
| 0013 / 0014 / 0015 | Substation / agriculture / methane-hyperspectral Stage 2 frameworks | all Proposed |
| 0016 | Methane hyperspectral Stage 2 selection (EMIT V002 positive) | Proposed |
| 0017 / 0018 | Substation / agriculture Stage 2 selections (both deferred) | Proposed |
| 0019 | Methane TDLAS Stage 1 framework | Proposed |
| **0020** | **Methane OGI Stage 1 framework (this)** | **Proposed** |

**No code changes. No registry changes. No metric shifts. No model card changes.** OGI head stays at `0.1.0-candidate` (synthetic-only). Pytest 197/197 (no code touched). The ADR is the deliverable; nothing else changed.
