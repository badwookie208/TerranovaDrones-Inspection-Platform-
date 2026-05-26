# Platform discipline scorecard — 2026-06-04 (refresh of 2026-05-28)

Second snapshot of platform discipline state. The first (2026-05-28; 66th-follow-up) surfaced the **systemic candidate-promotion reviewer gap** that drove 9 days of corrective work. This refresh documents the platform's mature discipline architecture and the workstreams that remain open.

The 66th scorecard's framing — "snapshot, not roadmap" — still applies. This is what is, as of 2026-06-04.

## What changed since 2026-05-28

| Day | Follow-up | Headline |
|---|---|---|
| 2026-05-28 | 66th | Scorecard surfaces systemic reviewer-gap |
| 2026-05-28 | 67th | Substation retroactive review (workstream A part 1) |
| 2026-05-28 | 68th | Methane retroactive review (workstream A part 2) |
| 2026-05-28 | 69th | Agriculture retroactive review (workstream A part 3) — closes workstream A |
| 2026-05-29 | 70th | Critical fix: `detect.py` wiring (`from_pretrained()`) across 4 orchestrators |
| 2026-05-30 | 71st | E2E smoke test validates 70th (solar + agriculture); validate-after-fixing pattern |
| 2026-05-31 | 72nd | Critical fix: substation orchestrator RGB→luminance dispatch; 4-of-4 e2e |
| 2026-06-01 | 73rd | Visible-by-default discipline: orchestrator-caught-exception capture in smoke test |
| 2026-06-02 | 74th | 6-of-6 smoke coverage (multi-modality / multi-sensor) |
| 2026-06-03 | 75th | Stage-aware discipline refinement; 8-of-8 coverage; TDLAS contract gap surfaced |

**1 Critical + 1 Major fix** at the inference orchestrator layer (70th + 72nd). **21 Major + 30+ minor fixes** from workstream A's retroactive reviews. The Stage 2 architecture revision (64th, pre-scorecard) yielded the 5th honesty pattern + the diagnostic-only `0.3.0a-diagnostic.pt`.

## Discipline architecture status

The platform now has a 3-layer discipline architecture:

### Layer 1 — Per-commit honesty patterns (5)

| # | Pattern | First triggered |
|---|---|---|
| 1 | Honest withdrawal | ADR-0009 → ADR-0011 (47th) |
| 2 | Phase A inspection before bulk download | Stanford lesson (49th) |
| 3 | License verbatim verification on host page | Roboflow rejection (61st) |
| 4 | No-fabricated-metrics qualitative-only eval | Mendeley (63rd) |
| 5 | Honest-negative + diagnostic-retention | Solar Stage 2 (64th) |

### Layer 2 — Per-workstream meta-discipline patterns (4)

| # | Pattern | Established |
|---|---|---|
| 1 | Take-stock-after-N | 66th |
| 2 | Cross-domain spot check | 70th |
| 3 | Validate-after-fixing | 71st |
| 4 | Visible-by-default | 73rd |

### Layer 3 — Operational artifacts (2)

| Artifact | Path | Purpose |
|---|---|---|
| Candidate-promotion checklist | `docs/templates/candidate-promotion-checklist.md` | Operationalises layers 1-2 at the promotion moment. Auto-loaded via CLAUDE.md working agreement #8. |
| E2E smoke test diagnostic | `scripts/smoke_test_detect_e2e.py` | 8-of-8 dispatch coverage; stage-aware silent-exception capture; exit code 1 on candidate-stage failure. |

## Domain × discipline matrix (refreshed)

The 66th scorecard's matrix, updated with the 9-day arc's outcomes:

| Domain | 1 ADR | 2 License | 3 Phase A | 4 Scaffold review | 5 Candidate shipped | 6 **Promotion review** | 7 Cross-distribution held-out | 8 Honesty patterns triggered | 9 Stage 2 framework ADR | 10 Stage 2 architecture revision |
|---|---|---|---|---|---|---|---|---|---|---|
| **Solar** | ✓ ADR-0001 | ✓ MIT | n/a | ✓ 2026-05-22 | ✓ `hotspot_unet-0.2.0-candidate` | ✓ **65th retroactive** | ✓ 59th + 63rd | honest-negative (64th) | ✓ ADR-0012 | ✓ 0.3.0a-diagnostic |
| **Methane** | ✓ ADR-0011 (supersedes 0009) | ✓ CC0 | ✓ ADR-0011 Step 1 | ✓ 2026-05-20 | ✓ `hyperspectral_plume_detector-0.2.0-candidate` | ✓ **68th retroactive** | ✓ 57th (EMIT) | withdrawal (0009→0011); scaffold-gap surfaced (75th TDLAS) | ❌ no analogue | ❌ not attempted |
| **Agriculture** | ✓ ADR-0006 | ✓ CC-BY 4.0 | n/a | ✓ 2026-05-22 | ✓ `plant_counter-0.2.0-candidate` | ✓ **69th retroactive** | ✓ 58th | none as primary actor | ❌ no analogue | ❌ not attempted |
| **Substation** | ✓ ADR-0007 | ✓ Apache-2.0 | n/a | ✓ 2026-05-22 | ✓ `component_classifier-0.2.0-candidate` | ✓ **67th retroactive** | ✓ 60th | rejection (Roboflow 61st) | ❌ no analogue | ❌ not attempted |

**Changes from the 66th scorecard**:
- Column 6 (candidate-promotion reviewer pass): all 4 ✓ now (was 1 ✓ + 3 ❌). **Workstream A closed.**
- Column 8 (honesty patterns): methane gained "scaffold-gap surfaced" via the 75th-follow-up TDLAS finding.
- Columns 9-10 (Stage 2 framework + architecture revision): unchanged. **Workstream B + D remain open.**

## Workstream status

| Workstream | 66th status | 76th status | Notes |
|---|---|---|---|
| **A** — Retroactive candidate-promotion reviewer passes | High priority; open | ✓ **CLOSED** (67th + 68th + 69th) | All 3 deferred domains reviewed; 1 Critical + 21 Major fixed; honest documentation corrections landed. |
| **B** — Stage 2 framework ADRs for methane/agriculture/substation | Medium priority; open | Open — same status | Substantive research-heavy work; no progress. |
| **C** — Process control for reviewer-gate compliance | Low priority; open | ✓ **CLOSED** (70th + 73rd + 75th) | `candidate-promotion-checklist.md` landed (70th); §Evaluation refined for `from_pretrained` wiring (70th) + silent-exception discipline (73rd) + stage-aware refinement (75th). CLAUDE.md #8 added. |
| **D** — Proactive honesty trigger in agriculture or substation | Low ad-hoc; open | Open — same status | Substation has triggered rejection-pattern (61st Roboflow); not "primary actor" per the original D definition. Agriculture still has no primary-actor pattern. |

## New workstream items discovered since 66th

These emerged organically from the 9-day arc:

| Item | Severity | Status | Origin |
|---|---|---|---|
| `detect.py` `from_pretrained()` wiring (4 domains) | Critical | ✓ Closed (70th) | Substation reviewer ms5; cross-domain spot check found 4-of-4 |
| Substation RGB→luminance dispatch | Critical | ✓ Closed (72nd) | 4-of-4 e2e completion |
| Stage-aware smoke-test discipline | Medium | ✓ Closed (75th) | TDLAS scaffold-mode silent exception |
| **TDLAS contract gap** | Medium | Open | 75th — forward-looking work for future TDLAS adoption ADR; treated as known scaffold-mode wiring debt; surfaced visibly by smoke test as `PASS_WITH_SCAFFOLD_GAP` |
| Methane/tdlas + substation/uv_corona smoke coverage | Low | ✓ Closed (74th + 75th) | Deferred from 74th; closed 75th |

## Recommended next workstreams (priority order)

In priority order for the next operator iteration:

### A. **Workstream B kickoff** (HIGH; previously medium)

Author the most-impactful Stage 2 framework ADR. Suggested order:
1. **Substation Stage 2** — operationally motivated: 3-of-10 zero-coverage classes + thermal vs luminance gap (67th-follow-up findings). A thermal-corpus adoption ADR would close these documented gaps.
2. **Agriculture Stage 2** — extends crop coverage beyond wheat (GWHD). ADR-0005's "7 candidates enumerated" already provides the candidate roster; would mostly be promoting that to a Stage 2 framework with license verification + Phase A planning per candidate.
3. **Methane Stage 2** — extends beyond AVIRIS-NG California (e.g., EMIT global, per-tenant LDAR data, Stanford METEC if re-evaluated post-restructure).

Cost estimate: ~1 day per ADR = 3 days total.

### B. **Close the TDLAS contract gap** (MEDIUM; new)

Per the 75th-follow-up, this is forward-looking work. Closing it would either:
1. Author a minimal TDLAS adoption ADR (analogous to ADR-0011 for methane hyperspectral) that defines the data shape contract reconciliation; OR
2. Author a contract-bridge fix in the orchestrator (`ndarray → GeoDataFrame` conversion at dispatch time) without a full adoption ADR.

Option 2 is cheaper but less aligned with the discipline pattern; Option 1 is more substantial but better-grounded.

### C. **Workstream D** (LOW; ad-hoc)

Proactive honesty-pattern trigger in agriculture. Pick a corpus that's STRUCTURALLY expected to produce an honest negative — e.g., a wheat dataset from a substantially different growth stage or imaging modality. The point is exercising the discipline-pattern muscle in agriculture before a real-world workstream demands it.

### D. **Routine refreshes** (LOW)

- Next scorecard snapshot at 100th-follow-up milestone OR when the next systemic question surfaces (whichever comes first).
- Annual sweep of license verifications per ADR-0008 §Criterion 3 discipline (next due ~2027-05).
- Recurring `smoke_test_detect_e2e.py` invocation on any commit that touches `detect.py` or a head's `from_pretrained()`.

## What this scorecard is NOT

Per the 66th scorecard's own caveat:
- NOT a regulatory artifact. Regulator-side compliance is in the audit-doc series.
- NOT a metrics scorecard. Per-head performance numbers live in model cards.
- NOT a roadmap. It's the platform discipline state as of 2026-06-04.
- NOT a substitute for executing the workstreams it identifies.

## Cross-references

- `docs/compliance/platform-discipline-scorecard-2026-05-28.md` — the first scorecard.
- 66th-follow-up — the scorecard's first author + workstream framework.
- 75th-follow-up — yesterday's stage-aware discipline refinement.
- `docs/templates/candidate-promotion-checklist.md` — operational artifact.
- `scripts/smoke_test_detect_e2e.py` — diagnostic artifact.

## Snapshot caveats

- Date: 2026-06-04 (simulated).
- Audit-doc follow-up count: 75 closed, 76th in flight (this scorecard).
- Last commit on `main` (pre-this-refresh): `efaf683c` (75th follow-up).
- Pytest: 197/197 passing (unchanged across the 9-day arc).
- All four domain head registries unchanged at `*-0.2.0-candidate` (no `-shadow` advancement; cv-ml hard rule's customer-site requirement still gating).
