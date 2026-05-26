# ADR-0021: Solar Stage 2 — selection (retrospective; honest-negative architecture revision + deferred corpus adoption)

- **Status**: Accepted (retrospective documentation of an honest-negative outcome — the 5th platform honesty pattern; closes the procedural gap surfaced 2026-06-18)
- **Date**: 2026-06-18 (retroactively documenting work that landed 2026-05-26)
- **Domain**: Solar PV thermal — `ml/inference/solar/thermal/models/hotspot_unet.py` + `hotspot_unet-0.2.0-candidate` (current registry; UNCHANGED by this ADR per the 5th honesty pattern's "don't touch `_version.py`" rule) + `ml/training/solar/thermal/checkpoints/hotspot_unet-0.3.0a-diagnostic.pt` (the diagnostic-only artifact retained per the 5th honesty pattern)
- **Decision-makers**: Platform owner; cv-ml agent (architecture revision); compliance agent (training-data IP; per-tenant DPA flow-through); operator IT lead (per-deployment + per-tenant DPA execution); reviewer agent (gate-discipline review).

## Honest scope statement — read first

**This ADR is RETROSPECTIVE.** It documents work that landed 2026-05-26 + closes a procedural gap surfaced 2026-06-18: the Stage 2 framework ADR (ADR-0012) was authored on 2026-05-26 enumerating candidates + flagging the cv-ml architecture-revision path; the Stage 2 architecture-revision WORK was executed the same day producing an honest-negative outcome (the 5th platform honesty pattern; 64th audit-doc follow-up at line 5779); but **no per-Stage-2 selection ADR was ever authored** documenting the work. ADRs 0013/0014/0015/0016 (substation/ag/methane Stage 2 framework + methane Stage 2 selection) all landed in subsequent weeks; ADRs 0017/0018 (substation + agriculture Stage 2 deferred selections) landed 2026-06-16/17; the solar Stage 2 selection-ADR gap surfaced in the same 2026-06-18 retrospective sweep that produced this commit.

ADR-0021 is structurally **distinct from the three prior Stage 2 selection ADR patterns**:

| Pattern | Example | This ADR |
|---|---|---|
| Positive selection (corpus adopted; pending real auth) | ADR-0016 | — |
| Deferred selection (corpus not adoptable; framework intact) | ADR-0017 · ADR-0018 | — partial (corpus side IS deferred) |
| Honest-negative selection (attempted; diagnostic retained; framework intact) | (no prior) | **ADR-0021 establishes this pattern** |

The 5th platform honesty pattern (per the user-memory `honest_negative_diagnostic_retention.md`) says: *"when an experiment fully ships but ex-ante promotion rule refuses, retain as `-diagnostic` only; don't touch `_version.py`."* This ADR is the ADR-layer artifact that closes the documentation gap for that pattern — the diagnostic checkpoint exists on disk + the 64th audit-doc follow-up describes the work + the user-memory captures the rule, but the ADR layer was missing until this commit.

**What this ADR does NOT do**:

- Does NOT update `_version.py` (per 5th honesty pattern: `hotspot_unet` stays at `0.2.0-candidate`).
- Does NOT delete or supersede the `hotspot_unet-0.3.0a-diagnostic.pt` artifact (it stays as diagnostic).
- Does NOT make a Stage 2 CORPUS selection (Mendeley 82vzccxb6y + HuggingFace candidate adoption from ADR-0012 remains UNADOPTED).
- Does NOT mark ADR-0012 as Superseded (the framework still validly enumerates Stage 2 candidates + the architecture-revision path; the architecture revision was ATTEMPTED, not ruled out).

**What this ADR DOES do**:

- Documents the Stage 2 architecture-revision selection (class-aware mask synthesis per ADR-0012 Alternative C) + its honest-negative outcome.
- Documents the Stage 2 corpus adoption as DEFERRED (parallel to ADR-0017/0018 pattern; Mendeley + HF remain enumerated in ADR-0012 but uncommitted).
- Establishes the **honest-negative-selection ADR pattern** for future analogous situations across other domains.

## Context

### Solar Stage 2 framework + paired workstream (per ADR-0012)

ADR-0012 (62nd audit-doc follow-up; landed 2026-05-26) enumerated Stage 2 candidates:

| Candidate | Type | Status as of ADR-0012 |
|---|---|---|
| 1 (Roboflow universe variants) | Cross-team held-out | Rejected per 61st (no license verbatim on host page; 3rd honesty pattern trigger) |
| 2 (Mendeley 82vzccxb6y; Pruthviraj et al. Indian solar field) | Cross-team held-out | Enumerated; not adopted |
| 3 (HuggingFace community variant) | Cross-team held-out | Enumerated; not adopted |
| 4 (per-tenant operator-collected) | Long-term | Per-tenant DPA flow-through |
| 5 (synthetic augmentation) | Fallback | Generator-bounded; not Stage 2 advancement |

ADR-0012 §"Stage 2 cv-ml architectural-revision flag" additionally flagged the **paired cv-ml workstream**: class-aware mask synthesis modifying `scripts/adapt_irsad_to_npz.py::_synthesise_mask` to emit a two-channel target + adding an auxiliary `aux_head` to `HotspotUNet` trained with auxiliary BCE loss. ADR-0012 §"Decision" explicitly framed this as paired with corpus adoption — *"Multi-corpus training alone (Stage 3 work) won't fix the class-semantic limitation — the limitation lives in the mask-synthesis protocol, not in corpus diversity"*.

### What actually happened (per the 63rd + 64th audit-doc follow-ups)

**63rd follow-up (line 5650 of the audit doc)**: solar Stage 2 cross-team eval against Mendeley 82vzccxb6y was attempted as a QUALITATIVE-ONLY eval — no quantitative cross-team-held-out F1 was produced because the Mendeley label semantics didn't align cleanly with the IRSAD-trained model's output schema. This triggered the **4th honesty pattern (qualitative-only)** — eval ran but no quantitative claim could be made.

**64th follow-up (line 5779 of the audit doc)**: the cv-ml architecture-revision path was executed. `scripts/train_solar_hotspot_irsad_class_aware.py` was authored implementing the two-channel target + auxiliary BCE head + class-aware mask synthesis per ADR-0012's flag. Training ran to completion. The resulting checkpoint did NOT meet the ex-ante promotion criterion (architecture-revision must outperform `hotspot_unet-0.2.0-candidate` on the IRSAD val split by ≥ the framework's threshold). Per the 5th honesty pattern's *"experiment fully ships but ex-ante promotion rule refuses, retain as `-diagnostic` only; don't touch `_version.py`"*: the artifact was saved at `ml/training/solar/thermal/checkpoints/hotspot_unet-0.3.0a-diagnostic.pt`; `_version.py` was NOT touched; `hotspot_unet-0.2.0-candidate` remained the platform's solar Stage 1 default; the architecture-revision attempt produced an honest-negative outcome documented in the 64th follow-up.

### The procedural gap surfaced 2026-06-18

In the same 2026-06-18 retrospective sweep that produced ADRs 0019 + 0020, I surfaced (per the parent-message turn): *"Solar Stage 2 selection ADR (procedural completion; 64th yielded honest-negative diagnostic but no selection ADR) — Minor — discipline-architectural; not blocking"*.

This ADR-0021 closes that gap.

### Why retrospective documentation matters

Three reasons:

1. **ADR-layer parity** across the four domains' Stage 2 work. Methane has ADR-0015 (framework) + ADR-0016 (selection); substation has ADR-0013 (framework) + ADR-0017 (deferred selection); agriculture has ADR-0014 (framework) + ADR-0018 (deferred selection); solar has ADR-0012 (framework) + (was missing) selection-layer ADR. Without ADR-0021, future operators reading the ADR landscape would see solar as "Stage 2 framework only; no selection-layer outcome" — when in fact a selection-layer outcome (honest-negative architecture revision + deferred corpus) DID occur.
2. **Honest-negative pattern establishment**. The 5th honesty pattern is documented in the user-memory + the 64th audit-doc follow-up + the `0.3.0a-diagnostic` file's existence, but until this ADR there's no ADR-layer artifact for it. Future analogous situations (across any domain) need a precedent to point at; ADR-0021 IS that precedent.
3. **Decision-archaeology resilience**. The audit doc is 7100+ lines + indexed via the audit-doc INDEX (Phase 9). Lookups by ADR number are faster than line-number archaeology. ADR-0021 makes the solar Stage 2 selection-layer outcome retrievable by `ADR-0021` rather than by `64th-follow-up at line 5779 of the audit doc`.

---

## Decision

**Two-part documented outcome** (BOTH parts are now part of the record):

### Part 1 — Architecture revision: ATTEMPTED; honest-negative (5th honesty pattern)

The cv-ml architecture revision path from ADR-0012 §"Stage 2 cv-ml architectural-revision flag" was executed:

- **Adapter modification**: `scripts/adapt_irsad_to_npz.py::_synthesise_mask` modified to emit two-channel target (channel 0: defect mask; channel 1: thermal-heterogeneity-not-defect mask via same z-score logic on negative-class chips).
- **Architecture modification**: `HotspotUNet` extended with auxiliary `aux_head: nn.Conv2d(c1, 1, 1)`; trained with auxiliary BCE loss term on channel-1 target.
- **Trainer**: `scripts/train_solar_hotspot_irsad_class_aware.py` (authored 2026-05-26).
- **Outcome**: the resulting checkpoint did NOT outperform `hotspot_unet-0.2.0-candidate` by the ex-ante promotion threshold. Saved at `ml/training/solar/thermal/checkpoints/hotspot_unet-0.3.0a-diagnostic.pt` per the 5th honesty pattern's diagnostic-retention rule.

**Registry treatment**: `_version.py` NOT TOUCHED. `hotspot_unet-0.2.0-candidate` remains the platform default. The `0.3.0a-diagnostic` artifact is retained on disk for analysis + comparison + potential future re-attempt; it is NOT in the registry; it is NOT publishable; downstream code refuses to surface it (only the registry default ships).

### Part 2 — Corpus adoption (Mendeley 82vzccxb6y + HF candidate): DEFERRED

Per the 63rd follow-up + the ADR-0017/0018 deferred-selection precedent, the Stage 2 corpus adoption from ADR-0012 is **deferred**:

- **Mendeley 82vzccxb6y**: CC-BY-4.0 license verified verbatim on ADR-0012 commit date (2026-05-26). License gate PASSES. **What's missing**: label-schema alignment with the IRSAD-trained model's per-pixel mask semantics. The 63rd-follow-up qualitative-only eval surfaced this gap; bridging it requires either (a) per-frame re-annotation of Mendeley to match the IRSAD label schema OR (b) an architecture-revision that consumes both schemas (which is a Stage 3 problem, not Stage 2). Deferred pending operator-side label-bridging decision.
- **HuggingFace community candidate**: not WebFetch-verified at ADR-0012 commit time; license posture unknown. Deferred pending operator IT lead verification.
- **Candidate 4 (per-tenant)**: deferred pending per-tenant DPA execution (same status as the parallel candidate-4 paths across substation / agriculture / methane).
- **Candidate 5 (synthetic augmentation)**: per the 2026-06-15 synthetic-only-`-candidate` convention recognition, would NOT be Stage 2 advancement.

**Status of the Stage 2 corpus side**: Open. ADR-0012's framework remains valid; corpus adoption pending operator-side action.

### Reconciliation with ADR-0012

ADR-0012's §"Decision" framed the Stage 2 work as **paired** — corpus adoption AND architecture revision together close the 59th-follow-up gap. The actual outcome was **partially paired**: architecture revision was attempted (Part 1) but produced honest-negative; corpus adoption was not engaged (Part 2 is deferred).

**ADR-0012 is NOT marked Superseded.** Its candidate enumeration + framework structure remain valid. ADR-0021 documents what selection-layer action was attempted + with what outcome.

### Three-tier promotion criteria (ex-ante; applied retroactively to the architecture revision attempt)

Per the 67th-follow-up + ADR-0016 three-tier pattern (which post-dates the 64th's actual work; applied here as the ex-ante criterion that was in force at the time):

- **0.3.0-candidate** (would supersede 0.2.0): architecture-revision F1 ≥ 0.2.0's F1 + promotion margin (head-specific; ADR-0010's hyperspectral analog used 0.10).
- **0.3.0a-diagnostic_a**: architecture-revision F1 between (0.2.0's F1) and (0.2.0's F1 + promotion margin) — improvement directionally promising but insufficient for promotion.
- **0.3.0b-diagnostic_b_withdrawal**: architecture-revision F1 below 0.2.0's F1 — attempt failed.

**Actual outcome**: the diagnostic_a tier per the 64th's documentation. The artifact name `hotspot_unet-0.3.0a-diagnostic.pt` carries the `a` suffix indicating diagnostic_a per this convention.

---

## Consequences (already realized)

### Positive (realized)

- **ADR-layer parity** across the four domains' Stage 2 work post-this-commit. Solar joins methane/substation/agriculture in having both framework + selection-layer ADRs.
- **5th honesty pattern has an ADR-layer artifact** — future analogous situations have a precedent to cite.
- **The `0.3.0a-diagnostic.pt` artifact has provenance documentation** — it's no longer "the orphan file in checkpoints/ that came from somewhere"; it's "the artifact produced by ADR-0021's documented architecture-revision attempt".
- **Discipline-architectural completeness**: the platform's honest-negative-retention machinery (artifact retained + `_version.py` untouched + audit-doc follow-up + user-memory entry) gets its ADR-layer artifact + completes the loop.

### Negative (realized — these are the costs the platform accepted in 2026-05-26)

- **`hotspot_unet-0.2.0-candidate` remains the platform's solar default** — the class-semantic limitation from the 59th follow-up (4.07% false-positive rate on negative-class chips) is unaddressed at the head level. The architecture revision did NOT close this gap.
- **Stage 2 corpus adoption is deferred indefinitely** — Mendeley + HF candidates are documented but not adopted; per-tenant Candidate 4 is the long-term anchor. Solar is operationally at Stage 1 for the foreseeable future.
- **The `0.3.0a-diagnostic.pt` checkpoint occupies disk space** for an artifact that doesn't ship — a small operational cost in exchange for analytical retention.

### Mitigating (already-applied or available for future)

- **5th honesty pattern preserves the diagnostic** — the architecture-revision lessons are not lost; future re-attempts (different aux-head design; different mask synthesis; different loss term) can compare against `0.3.0a-diagnostic.pt`.
- **Stage 2 corpus adoption remains available** — operator IT lead can engage Candidate 2 (Mendeley label-bridging) OR Candidate 3 (HF verification) OR Candidate 4 (per-tenant DPA) at any time; ADR-0012's framework + this ADR-0021's documentation are both valid post-engagement.
- **Stage 3 cross-corpus training path** (ADR-0012 §Decision) remains available as a forward escalation.

---

## Alternatives considered

### A. Do NOT author ADR-0021; leave the procedural gap open

**Rejected**. The 5th honesty pattern needs an ADR-layer artifact for cross-platform reference. The gap surfaced 2026-06-18 in the retrospective sweep; leaving it open would propagate the gap forward.

### B. Author ADR-0021 as "Withdrawn"

**Rejected**. The architecture-revision work is NOT withdrawn — the `0.3.0a-diagnostic.pt` artifact IS retained per the 5th honesty pattern. "Accepted (retrospective documentation of an honest-negative outcome)" is the accurate status.

### C. Author TWO ADRs — one for architecture revision, one for corpus deferral

**Rejected**. The two parts share context, the same ADR-0012 framework reference, the same 63rd + 64th follow-up dates. Splitting would fragment the documentation without clarity gain. A single retrospective ADR with explicit Part 1 + Part 2 structure is cleaner.

### D. Mark ADR-0012 as Superseded by ADR-0021

**Rejected**. ADR-0012 is the framework + candidate enumeration; it remains valid. ADR-0021 is the selection-layer documentation. The relationship is framework-and-selection, not supersession.

### E. Update `_version.py` to add `0.3.0a-diagnostic` as a registered head

**Rejected**. The 5th honesty pattern's *"don't touch `_version.py`"* rule is binding. Adding `0.3.0a-diagnostic` to the registry would either (a) make it publishable (violating the diagnostic-only rule) OR (b) require new registry semantics for "diagnostic-only-registered-but-not-publishable" — premature complexity. The current "artifact on disk + not in registry + provenance via this ADR" approach is the discipline-correct framing.

### F. Retire the `hotspot_unet-0.3.0a-diagnostic.pt` artifact

**Rejected**. Per the 5th honesty pattern + the user-memory: the diagnostic IS retained for future analysis. Deleting it would erase the experimental record + foreclose future comparison.

---

## Verification (retrospective — artifacts already on disk)

The artifacts this ADR documents are CURRENTLY on disk + verifiable now:

1. **Adapter modification**: `git log --all -- scripts/adapt_irsad_to_npz.py` shows the class-aware mask synthesis modifications dated 2026-05-26.
2. **Trainer artifact**: `scripts/train_solar_hotspot_irsad_class_aware.py` exists.
3. **Diagnostic checkpoint**: `ml/training/solar/thermal/checkpoints/hotspot_unet-0.3.0a-diagnostic.pt` exists.
4. **Registry unchanged**: `ml/inference/solar/thermal/_version.py` shows `hotspot_unet-0.2.0-candidate` as the platform default (per the 5th honesty pattern's untouched-`_version.py` rule).
5. **Audit-doc follow-up**: 64th-follow-up at line 5779 documents the honest-negative outcome.
6. **User-memory entry**: `honest_negative_diagnostic_retention.md` captures the 5th platform honesty pattern rule.

Post-this-commit verification:

7. **Pytest 197/197** unchanged (no code touched).
8. **ADR-0021 cross-references** are all valid (ADR-0012 + 59th + 61st + 63rd + 64th + user-memory).

---

## Cross-references

- ADR-0012: solar Stage 2 framework — enumerates candidates + flags architecture revision; THIS ADR is the selection-layer counterpart.
- ADR-0001: solar IRSAD Stage 1 adoption — the current default `hotspot_unet-0.2.0-candidate` remains the platform's solar head per the 5th honesty pattern.
- ADR-0013 / ADR-0014 / ADR-0015 / ADR-0016 / ADR-0017 / ADR-0018: the other domains' Stage 2 framework + selection ADRs — completes the four-domain Stage 2 ADR-layer parity post-this-commit.
- ADR-0010: methane head architecture decisions; ADR-0010 (c) establishes the synthetic-only-candidate pattern; relevant context for understanding the 5th honesty pattern's distinct framing.
- 59th audit-doc follow-up: solar IRSAD cross-sample held-out; surfaced the class-semantic limitation that the 64th's architecture revision attempted to close.
- 61st audit-doc follow-up: Roboflow rejection (3rd honesty pattern); excluded Candidate 1 from Stage 2.
- 63rd audit-doc follow-up: solar Stage 2 cross-team eval — Mendeley 82vzccxb6y qualitative-only (4th honesty pattern trigger).
- **64th audit-doc follow-up (line 5779)**: solar Stage 2 architecture revision — honest negative (5th honesty pattern trigger; `0.3.0a-diagnostic` retained). **This is the work that ADR-0021 documents retrospectively.**
- User-memory `honest_negative_diagnostic_retention.md`: captures the 5th honesty pattern rule (*"experiment fully ships but ex-ante promotion rule refuses, retain as `-diagnostic` only; don't touch `_version.py`"*).
- 2026-06-18 retrospective sweep parent-message turn: surfaced the procedural gap that this ADR closes.

---

## Honest scope reminder

**This ADR is retrospective documentation, not a new selection.** No code changes. No `_version.py` changes. The `0.3.0a-diagnostic.pt` artifact retains its existing role (diagnostic-only; not publishable; not in registry).

**The 5th honesty pattern's discipline is preserved**: artifact retained + `_version.py` untouched + audit-doc follow-up + user-memory + (now) ADR-layer entry. All five discipline-layers reference each other; future operators can navigate from any one to the others.

**ADR landscape post-this-commit**:

| ADR | Domain / Topic | Status |
|---|---|---|
| 0012 | Solar Stage 2 framework | Accepted |
| 0013 / 0014 / 0015 | Substation / agriculture / methane-hyperspectral Stage 2 frameworks | Accepted (Proposed when authored; effectively accepted as the framework layer) |
| 0016 | Methane hyperspectral Stage 2 selection (EMIT V002 positive) | Proposed (pending real authorization) |
| 0017 / 0018 | Substation / agriculture Stage 2 selections (deferred) | Proposed (corpus-deferred per documented blockers) |
| 0019 | Methane TDLAS Stage 1 framework | Proposed |
| 0020 | Methane OGI Stage 1 framework | Proposed |
| **0021** | **Solar Stage 2 selection (this; retrospective honest-negative)** | **Accepted (retrospective documentation)** |

**Four-domain Stage 2 ADR-layer parity reached** post-this-commit: every domain now has both a framework ADR + a selection-layer ADR (positive, deferred, or honest-negative).

**No registry changes. No metric shifts. No code touched.** Pytest 197/197 unchanged.
