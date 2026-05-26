# Platform discipline scorecard — 2026-06-15 (refresh of 2026-06-04)

Third snapshot of platform discipline state. The first (2026-05-28; 66th-follow-up) surfaced the systemic candidate-promotion reviewer gap. The second (2026-06-04; 76th-follow-up) closed the 9-day discipline arc. This third refresh documents what changed in the 11 days since — including a Stage 2 workstream that procedurally completed but operationally did not.

Per the 66th + 76th framing: this is a **snapshot, not a roadmap**. What is, as of 2026-06-15.

## What changed since 2026-06-04

Two distinct cadence phases:

| Phase | Dates | Pattern |
|---|---|---|
| Post-arc operational fix | 2026-06-08 | 77th-follow-up: TDLAS defensive-typed-guard (first post-arc code fix) |
| Layer 3 second artifact | 2026-06-09 | 78th-follow-up: Phase A inspection checklist (`docs/templates/`) + CLAUDE.md #9 |
| **Cadence shift: standalone artifacts replace audit-doc follow-ups** | 2026-06-10 onward | Documented in INDEX §"Phase 9" |
| INDEX refresh | 2026-06-10 | Audit-doc navigation aid covering follow-ups 1-78 |
| Audit-doc entry-point link | 2026-06-10 | Header edit linking INDEX + 76th scorecard |
| EMIT V002 Phase A inspection | 2026-06-12 | First per-candidate Phase A executed against the 78th-follow-up checklist; PASS 4-of-4 gates |
| ADR-0016 Stage 2 selection | 2026-06-13 | First Stage 2 SELECTION ADR (Status: Proposed) |
| EMIT V002 adapter + trainer | 2026-06-13 | Code ships; syntax + import smoke verified; not run on real data |
| Trainer tier-gate + log fix | 2026-06-13 | Two bugs surfaced by synthetic stub run; fix verified |
| Authorization request + simulation | 2026-06-14 | All 4 authorizations granted in simulation; operational predicates NOT satisfied |
| Audit-trail review | 2026-06-15 | Surfaced 4 gaps (INDEX staleness + missing promotion-review files + this scorecard staleness + methane OGI synthetic-only candidate honesty) |
| INDEX refresh (Phase 9) | 2026-06-15 | Closed gap #1 — INDEX now bridges to post-78 standalone artifacts |

**Net change**: 0 critical fixes shipped; 0 registry updates; 0 metric shifts; **0 real-data Stage 2 adoptions**. The platform's discipline architecture exercised a complete adoption lifecycle on real artifacts that never executed.

## Discipline architecture status

The 3-layer architecture matured with one operational-artifact addition + one new discipline pattern:

### Layer 1 — Per-commit honesty patterns (5; unchanged)

Unchanged from 76th. The Stage 2 workstream did NOT trigger a new honesty pattern as primary actor — but it did exercise the existing simulation-vs-real-boundary discipline (see the simulation note at `emit-v002-bulk-download-authorization-request-2026-06-14.md:Simulation note`).

### Layer 2 — Per-workstream meta-discipline patterns (4; unchanged)

Unchanged from 76th. The audit-trail review on 2026-06-15 is an exercise of the 66th-established take-stock-after-N pattern; no new meta-pattern was needed.

### Layer 3 — Operational artifacts (3; ⬆ 1 from 76th)

| Artifact | Path | Established |
|---|---|---|
| Candidate-promotion checklist | `docs/templates/candidate-promotion-checklist.md` | 70th + 73rd + 75th |
| E2E smoke test diagnostic | `scripts/smoke_test_detect_e2e.py` | 71st-75th |
| **Phase A inspection checklist** | `docs/templates/phase-a-inspection-checklist.md` | **78th (new since 76th)** |

CLAUDE.md working agreements now include #8 (candidate-promotion checklist) and #9 (Phase A checklist).

### Quietly-established discipline pattern (not promoted to a Layer 2 entry)

The 2026-06-14 simulation note at `emit-v002-bulk-download-authorization-request-2026-06-14.md:Simulation note` documents — without separate follow-up — the discipline that **simulated workflows in audit-trail artifacts MUST be explicitly labeled as simulated**. This sits adjacent to the 5 honesty patterns (it's about HOW work is conducted) but isn't yet promoted to a numbered pattern entry; documented here as a known emergent discipline pending a future deliberate codification.

## Domain × discipline matrix (refreshed)

The 76th scorecard's matrix updated with current state:

| Domain | 1 ADR | 2 License | 3 Phase A | 4 Scaffold review | 5 Candidate shipped | 6 Promotion review | 7 Cross-distribution held-out | 8 Honesty patterns triggered | 9 Stage 2 framework ADR | 10 Stage 2 selection ADR | 11 Stage 2 architecture revision |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **Solar** | ✓ ADR-0001 | ✓ MIT | n/a | ✓ 2026-05-22 | ✓ `hotspot_unet-0.2.0-candidate` | ✓ 65th retroactive | ✓ 59th + 63rd | honest-negative (64th) | ✓ ADR-0012 | ❌ none | ✓ 0.3.0a-diagnostic |
| **Methane** | ✓ ADR-0011 (supersedes 0009) | ✓ CC0 | ✓ ADR-0011 Step 1 + **Phase A 2026-06-12 ✓** | ✓ 2026-05-20 | ✓ `hyperspectral_plume_detector-0.2.0-candidate` | ✓ 68th retroactive | ✓ 57th (EMIT) | withdrawal (0009→0011); scaffold-gap surfaced (75th TDLAS) | ✓ ADR-0015 | **✓ ADR-0016 (Proposed; simulation-authorized)** | ❌ not attempted |
| **Agriculture** | ✓ ADR-0006 | ✓ CC-BY 4.0 | n/a | ✓ 2026-05-22 | ✓ `plant_counter-0.2.0-candidate` | ✓ 69th retroactive | ✓ 58th | none as primary actor | ✓ ADR-0014 | ❌ none | ❌ not attempted |
| **Substation** | ✓ ADR-0007 | ✓ Apache-2.0 | n/a | ✓ 2026-05-22 | ✓ `component_classifier-0.2.0-candidate` | ✓ 67th retroactive | ✓ 60th | rejection (Roboflow 61st) | ✓ ADR-0013 | ❌ none | ❌ not attempted |

**Changes from the 76th scorecard**:
- Column 9 (Stage 2 framework ADR): was 1-of-4 (only solar); **now 4-of-4** (substation/agriculture/methane each landed their framework 2026-06-05/06/07).
- Column 10 (Stage 2 selection ADR): **new column** added — methane is 1-of-4; others remain open.
- Column 11 (Stage 2 architecture revision): renumbered from column 10 in the 76th; content unchanged (only solar attempted, yielding the 5th honesty pattern).
- Column 3 (Phase A): methane gains an explicit Phase A inspection completion mark (`Phase A 2026-06-12 ✓`).

## Workstream status

| Workstream | 66th status | 76th status | 2026-06-15 status |
|---|---|---|---|
| **A** — Retroactive promotion reviews | Open | ✓ CLOSED | Unchanged |
| **B** — Stage 2 framework ADRs | Open | Open | ✓ **CLOSED on framework axis** (4-of-4 frameworks); 1-of-4 selection ADRs landed; selections for solar/agriculture/substation remain open |
| **C** — Process control | Open | ✓ CLOSED | Unchanged + extended (Phase A checklist landed 78th) |
| **D** — Proactive honesty trigger | Open | Open | Unchanged — agriculture still has no primary-actor honesty pattern |

## Methane Stage 2 — procedurally complete, operationally not

The Stage 2 workstream for methane hyperspectral is the most-substantive change since the 76th. **All artifacts landed; zero operational adoption occurred**:

| Step | Artifact | Status |
|---|---|---|
| Framework ADR | ADR-0015 | ✓ landed 2026-06-07 |
| Phase A inspection | `phase-a-emit-v002-2026-06-12.md` | ✓ PASS 4-of-4 gates |
| Selection ADR | ADR-0016 | ✓ landed 2026-06-13; **Status: Proposed** |
| Adapter | `scripts/adapt_emit_l2bch4plm_to_npz.py` | ✓ shipped; syntax + smoke-run verified on synthetic data |
| Trainer | `scripts/train_methane_hyperspectral_emit_v002.py` | ✓ shipped; smoke-run on synthetic data |
| Trainer bug fix | `d517292e` | ✓ tier-gate + log fix; surfaced BY the synthetic stub run |
| Authorization request | `emit-v002-bulk-download-authorization-request-2026-06-14.md` | ✓ landed; **all 4 authorizations granted IN SIMULATION**; ADR-0016 stays Proposed |
| Bulk download | — | ❌ NOT EXECUTED |
| Real-data adapter run | — | ❌ NOT EXECUTED |
| Real-data training | — | ❌ NOT EXECUTED |
| Candidate-promotion checklist | — | ❌ NOT EXECUTED |
| `_version.py` bump | — | ❌ NOT EXECUTED (registry stays at `0.2.0-candidate` AVIRIS-NG Stage 1) |

The methane head IS at `-candidate`. The Stage 1 (AVIRIS-NG; ADR-0011) checkpoint flows through `detect.py` correctly (post-70th-follow-up `from_pretrained` wiring). Nothing operationally regressed.

**What this workstream demonstrated**: the discipline architecture supports a complete adoption-lifecycle execution on real artifacts with honest simulation/operational boundaries — when the credentialed step at the boundary isn't crossed, the artifacts land, the registry stays put, the audit trail records exactly what happened, no fabricated metrics enter the codebase. The simulation-vs-real boundary IS the load-bearing honesty discipline at this layer.

## Open gaps as of 2026-06-15

From the 2026-06-15 audit-trail review (committed at this scorecard's authoring):

| # | Gap | State |
|---|---|---|
| 1 | INDEX stale by 8 commits | ✓ **CLOSED** by the 2026-06-15 INDEX refresh — §"Phase 9 — Post-78 standalone artifacts" bridges the audit doc → post-78 artifact gap |
| 2 | `docs/reviews/<domain>-promotion-review-*.md` files don't exist; checklist's path is aspirational | ✓ **CLOSED 2026-06-15** by candidate-promotion-checklist amendment (Code §item 1 now permits EITHER `docs/reviews/...` standalone OR inline-in-audit-doc-follow-up). Downstream ADR references to the standalone path are preserved as design-intent records; the checklist supersedes for future decisions. |
| 3 | Scorecard stale | ✓ **CLOSED by THIS scorecard refresh** |
| 4 | Methane OGI synthetic-only-Stage-1 `-candidate` tag honesty | ✓ **CLOSED 2026-06-15** — re-inspection found the OGI model card already documents the synthetic-only status honestly (top-of-card "Training-data caveat" + stage-promotion-criteria "Note on synthetic-data candidate"). Same applies to `crop_stress_segmenter-0.1.0-candidate` (agriculture's synthetic-only-candidate sibling). The actual gap was platform-level acknowledgment, not per-card honesty. Closed via candidate-promotion checklist §Documentation amendment (new item) explicitly recognizing the synthetic-only-`-candidate` convention + naming the two heads currently using it. The original gap-#4 framing in the 2026-06-15 audit-trail review was a misread of the actual state — corrected via this closure annotation. |

Plus the prior 76th scorecard's open items still open:
- **Workstream B selection ADRs for solar/agriculture/substation**: would require Phase A inspections + selection ADRs analogous to ADR-0016. None imminent.
- **TDLAS Stage 1 adoption**: forward-looking work flagged in 75th + 77th; would require a TDLAS Stage 1 framework + Stage 1 selection ADR pair.
- **Workstream D**: agriculture proactive honesty trigger.

## Recommended next workstreams (priority order)

In priority order, none time-pressured:

### A. **Close gap #2 — reconcile promotion-review-file expectation** (LOW; bounded; ~30 min)

The candidate-promotion checklist (`docs/templates/candidate-promotion-checklist.md`) says reviewer output is "preserved at `docs/reviews/<domain>-promotion-review-<YYYY-MM-DD>.md`". The retroactive reviews from workstream A (65th + 67th + 68th + 69th) didn't follow this convention — output lives inline in the audit doc.

Two options:
1. Author 4 stub files at `docs/reviews/<domain>-promotion-review-2026-05-28.md` pointing back at the inline audit-doc entries.
2. Amend the checklist to say "preserved at `docs/reviews/...` OR inline in the audit-doc follow-up series."

Option 2 is less work + reflects what the platform actually does.

### B. **Close gap #4 — document methane OGI synthetic-only honesty** (LOW; ~1 hour)

`ml/inference/oil_gas/methane/_version.py` shows OGI at `0.1.0-candidate` despite no real-data adoption ADR. Add an honest framing — either a model card update under `ml/cards/oil_gas/methane/ogi_plume_unet.md` OR a brief follow-up entry documenting the synthetic-only Stage 1 status (mirrors the synthetic candidates in solar/agriculture/substation that the 70th-follow-up retroactive review framework documented).

### C. **Future real EMIT V002 adoption** (HIGH-impact-if-executed; multi-day; requires operator-side credentials)

The procedural artifact set ships ready. A future real attempt picks up at "operator IT lead creates a real EDL account" — every other artifact is reusable. Per the 2026-06-14 authorization request's §"Future real adoption": a new dated authorization-request file is created to keep the simulation-vs-real distinction unambiguous.

### D. **Substation / agriculture Stage 2 selection ADRs + Phase A inspections** (MEDIUM; multi-day per domain)

Each domain follows the same pattern methane just exercised: Phase A inspection → selection ADR → adapter + trainer → operator authorization → adoption. Substation's pathway might pull Candidate 6 (per-tenant) earlier than agriculture (Candidate 1 Agriculture-Vision is research-only by default; commercial path requires per-engagement Intelinair agreement).

### E. **Workstream D — proactive honesty trigger** (LOW; ad-hoc)

Per 76th: agriculture has triggered no primary-actor honesty pattern. Pick a structurally-likely-honest-negative experiment (small agriculture architecture revision OR a cross-team eval expected to fail) to exercise the discipline in agriculture.

## Cross-references

- `docs/compliance/platform-discipline-scorecard-2026-05-28.md` — first scorecard.
- `docs/compliance/platform-discipline-scorecard-2026-06-04.md` — second scorecard (this one supersedes).
- `docs/compliance/regulatory-threshold-audit-INDEX.md` — audit-doc navigation aid; §"Phase 9" complements this scorecard.
- 66th + 76th audit-doc follow-ups — the prior scorecards' authoring follow-ups.
- `docs/templates/candidate-promotion-checklist.md` + `docs/templates/phase-a-inspection-checklist.md` — operational artifacts.

## Snapshot caveats

- Date: 2026-06-15.
- Audit-doc follow-up count: 78 (unchanged since 78th on 2026-06-09). Post-78 work is in standalone artifacts per INDEX §"Phase 9".
- Last commit on `main` (pre-this-refresh): `6b4fc7f7` (2026-06-15 INDEX refresh).
- Pytest: 197/197 passing (unchanged across all post-76 work).
- Smoke test exit code: 0; `SILENT_EXC (candidate): 0`; 1 `PASS_WITH_SCAFFOLD_GAP` (methane TDLAS, expected).
- All four domain head registries unchanged at `*-0.2.0-candidate` (no `-shadow` advancement; no real Stage 2 adoptions; cv-ml hard rule's customer-site requirement still gating).

## Honest scope statement (final)

**The Stage 2 workstream is procedurally complete for methane and procedurally absent for solar/agriculture/substation selections.** The platform's discipline architecture is unchanged structurally (5 + 4 + 3 layers); the new Phase A checklist (78th) is the only Layer 3 addition since the 76th. The simulation-vs-real boundary established by the 2026-06-14 authorization-request work is the discipline pattern this scorecard refresh formally surfaces — pending a future deliberate codification as either a 6th honesty pattern OR a 5th meta-discipline pattern.

**Three scorecards in 18 simulated days**. Diminishing return on incremental refreshes. The 100th-follow-up routine refresh trigger from the 76th remains the formal default for a future fourth scorecard; if the platform's state changes materially before then (e.g., a real Stage 2 adoption lands, OR a new systemic gap surfaces), an earlier refresh is appropriate.
