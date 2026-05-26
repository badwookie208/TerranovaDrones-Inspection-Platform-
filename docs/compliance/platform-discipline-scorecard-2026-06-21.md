# Platform discipline scorecard — 2026-06-21 (refresh of 2026-06-15; documents the strategic focus pivot)

Fourth snapshot of platform discipline state. The first (2026-05-28; 66th-follow-up) surfaced the systemic candidate-promotion reviewer gap. The second (2026-06-04; 76th-follow-up) closed the 9-day discipline arc. The third (2026-06-15) documented post-78 cadence + simulation-vs-real boundary + Stage 2 framework parity (4-of-4). **This fourth refresh documents the strategic focus pivot landed via ADR-0025** + the cluster of Stage-1-selection + pre-design ADRs that landed in the intervening 6 days.

Per the 66th + 76th framing: this is a **snapshot, not a roadmap**. What is, as of 2026-06-21.

## The dominant 2026-06-21 theme: strategic focus pivot

The platform shifted from "4-domain platform with cross-domain discipline architecture" to "2-domain in-focus (solar + substation) + 2-domain stewardship (methane + agriculture)" via ADR-0025 (commit `84c5d354`).

**Strategic reasoning** (per ADR-0025 §Context):

| Reason | Detail |
|---|---|
| Time-to-revenue | 4-domain parallel carry ≈ 4× per-domain customer engagement cost; cutting 2 domains frees ~40-50% of remaining effort |
| Stack overlap | Solar + substation share ~70% of stack (radiometric thermal + ΔT severity + review UI + geo pipeline); methane (3 sensor types) + agriculture (RGB/multispectral count) are parallel stacks |
| Customer overlap | Utility-tenants own both substations + utility-scale solar; one DPA / sales engagement covers both |

**Operational impact** (this scorecard's 2026-06-21 state):

| Surface | State |
|---|---|
| Solar + substation | **IN FOCUS** — active investment continues; reviewer passes prioritized; Cand 6 per-tenant DPA flows are primary near-term path |
| Methane + agriculture | **STEWARDSHIP MODE** — 6 model cards carry stewardship-status callouts (commit `0b6dc989`); no new Stage 1/2/pre-design/adoption ADRs; existing artifacts preserved + cite-able |
| Discipline-architecture artifacts | **UNCHANGED + CROSS-DOMAIN** — audit doc, INDEX, checklists, scorecards remain authoritative across all 4 domains |
| Reactivation path | Single supersession ADR; cost-of-focus is REVERSIBLE in days, not months |

## What changed since 2026-06-15

A dense 6-day cluster of standalone-artifact work, capped by the strategic pivot:

| Date | Commit | Artifact | Type |
|---|---|---|---|
| 2026-06-16 | `a87b4ee3` | ADR-0017 substation Stage 2 selection (DEFERRED) | First deferred-selection ADR |
| 2026-06-17 | `493a576a` | ADR-0018 agriculture Stage 2 selection (DEFERRED) | Second deferred-selection ADR |
| 2026-06-17 | `4b1504f8` | INDEX refresh 2nd | Phase 9 +7 rows |
| 2026-06-18 | `213a18df` | ADR-0019 methane TDLAS Stage 1 framework | First Stage-1 framework for a scaffold-mode head |
| 2026-06-18 | `22d7109c` | INDEX refresh 3rd | Phase 9 +2 |
| 2026-06-18 | `d1ec08bb` | ADR-0020 methane OGI Stage 1 framework | Same-day pair with ADR-0019 |
| 2026-06-18 | `77065c69` | INDEX refresh 4th | Phase 9 +2 |
| 2026-06-18 | `3fba29c8` | ADR-0021 solar Stage 2 retrospective honest-negative | Establishes 3rd Stage-2 selection pattern |
| 2026-06-18 | `6d1767df` | INDEX refresh 5th | Phase 9 +2 + 5-honesty-patterns ADR-layer mapping |
| 2026-06-19 | `e6fdc3c5` | ADR-0022 methane OGI Stage 1 selection (DEFERRED) | Third deferred-selection; first Stage-1-layer |
| 2026-06-19 | `64d0a546` | INDEX refresh 6th | Phase 9 +2 |
| 2026-06-19 | `fd7cbd5e` | ADR-0023 methane TDLAS Stage 1 selection (DEFERRED) | Fourth deferred-selection; same-day pair with ADR-0022 |
| 2026-06-19 | `2e58a0c3` | INDEX refresh 7th | Phase 9 +2 |
| 2026-06-20 | `1f55e907` | ADR-0024 methane TDLAS contract-reconciliation pre-design (Option α) | First pre-design ADR pattern application |
| **2026-06-21** | **`84c5d354`** | **ADR-0025 platform-focus strategic pivot** | **First platform-wide prioritization ADR** |
| 2026-06-21 | `0b6dc989` | 6 model card stewardship-status callouts (3 methane + 3 ag) | Operationalizes ADR-0025 |
| 2026-06-21 | `e220f8b7` | INDEX refresh 8th | Phase 9 +5 rows + 2 new cross-ref shortcuts |
| 2026-06-21 | (this commit) | 4th scorecard | Documents the strategic pivot as the dominant theme |

**Net change**: 7 new ADRs (0017-0024) + 1 strategic-focus ADR (0025) + 6 stewardship-status callouts + 1 scorecard (this). 0 critical code fixes. 0 registry updates. **Methane domain reached Stage 1 framework parity across all three sensor types (ADR-0008/0019/0020) + first deferred-selection Stage 1 selections (ADR-0022/0023) — then entered stewardship mode via ADR-0025**. Solar Stage 2 ADR-layer parity closed via the retrospective ADR-0021.

## Discipline architecture status

### Layer 1 — Per-commit honesty patterns (5; unchanged)

Unchanged from 76th + 3rd-scorecard. The 7-ADR cluster + strategic pivot did NOT trigger new honesty patterns. All 5 patterns now have ADR-layer artifacts (per the INDEX cross-reference shortcut row, post-2026-06-18).

### Layer 2 — Per-workstream meta-discipline patterns (4; unchanged)

Unchanged. The strategic-focus pivot is a NEW class of work (platform-wide prioritization) but it was not classified as a new meta-discipline pattern because pivoting investment focus is a one-off strategic decision, not a repeatable discipline pattern.

### Layer 3 — Operational artifacts (3; unchanged)

Unchanged.

| Artifact | Path | Established |
|---|---|---|
| Candidate-promotion checklist | `docs/templates/candidate-promotion-checklist.md` | 70th + 73rd + 75th + 2026-06-15 (dual-path + synthetic-only convention) |
| E2E smoke test diagnostic | `scripts/smoke_test_detect_e2e.py` | 71st-75th |
| Phase A inspection checklist | `docs/templates/phase-a-inspection-checklist.md` | 78th |

### NEW: Strategic-focus annotation (pattern documented; not promoted to Layer 2)

ADR-0025 establishes the **strategic-focus-via-ADR pattern**: a platform-wide prioritization decision lands as an ADR + cascades into model card annotations + INDEX cross-references + scorecard documentation. Not yet a Layer 2 pattern (which requires repeat-application across workstreams); documented here as a structural artifact for future strategic-decision authors.

### NEW: Pre-design ADR pattern (documented; established by ADR-0010 + ADR-0024)

The 2026-06-20 ADR-0024 (TDLAS contract-reconciliation pre-design) generalizes the pattern first established by ADR-0010 (methane head architecture pre-design). Both ADRs make forward-design decisions BEFORE corpus selection lands. Together they establish the **forward-design ADR family**. Future pre-design ADRs across other workstreams can cite this pair as the pattern precedent.

## Domain × discipline matrix (refreshed with focus annotation)

| Domain | Focus | 1 ADR | 2 License | 3 Phase A | 4 Scaffold review | 5 Candidate | 6 Promotion review | 7 Cross-dist held-out | 8 Honesty patterns | 9 Stage 2 framework | 10 Stage 2 selection | 11 Stage 2 arch revision | 12 Stage 1 selection layer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Solar** | **IN FOCUS** | ✓ ADR-0001 | ✓ MIT | n/a | ✓ 2026-05-22 | ✓ `hotspot_unet-0.2.0-candidate` | ✓ 65th | ✓ 59th + 63rd | honest-negative (64th; **ADR-0021**) | ✓ ADR-0012 | ✓ **ADR-0021** (retrospective honest-negative) | ✓ 0.3.0a-diagnostic | n/a (Stage 1 = ADR-0001) |
| **Substation** | **IN FOCUS** | ✓ ADR-0007 | ✓ Apache-2.0 | n/a | ✓ 2026-05-22 | ✓ `component_classifier-0.2.0-candidate` | ✓ 67th | ✓ 60th | rejection (Roboflow 61st) | ✓ ADR-0013 | ✓ **ADR-0017** (deferred) | ❌ not attempted | n/a (Stage 1 = ADR-0007) |
| Methane (hyperspectral) | STEWARDSHIP | ✓ ADR-0011 | ✓ CC0 | ✓ Phase A 2026-06-12 | ✓ 2026-05-20 | ✓ `hyperspectral_plume_detector-0.2.0-candidate` | ✓ 68th | ✓ 57th | withdrawal (0009→0011) | ✓ ADR-0015 | ✓ ADR-0016 (Proposed; sim-authorized) | ❌ not attempted | n/a (Stage 1 = ADR-0011) |
| Methane (TDLAS) | STEWARDSHIP | ✓ ADR-0019 framework | n/a | ❌ deferred | n/a | `tdlas_plume_detector-0.1.0-scaffold` | n/a | n/a | scaffold-gap (75th) | n/a | n/a | n/a | ✓ ADR-0023 (deferred) + ADR-0024 pre-design |
| Methane (OGI) | STEWARDSHIP | ✓ ADR-0020 framework | n/a | ❌ deferred | n/a | `ogi_plume_unet-0.1.0-candidate` (synthetic-only per 2026-06-15) | n/a | n/a | n/a | n/a | n/a | n/a | ✓ ADR-0022 (deferred) |
| Agriculture | STEWARDSHIP | ✓ ADR-0006 | ✓ CC-BY 4.0 | n/a | ✓ 2026-05-22 | ✓ `plant_counter-0.2.0-candidate` | ✓ 69th | ✓ 58th | none as primary actor | ✓ ADR-0014 | ✓ **ADR-0018** (deferred) | ❌ not attempted | n/a (Stage 1 = ADR-0006) |

**Key matrix changes from the 3rd (2026-06-15) scorecard**:

- New "Focus" column added as the leftmost annotation; 2 IN FOCUS + 4 STEWARDSHIP entries (methane split into 3 sensor-type rows; agriculture stays as single row).
- Column 10 (Stage 2 selection): **4 of 6 sub-domain rows now have selection-layer ADRs** (was 1 at 2026-06-15) — ADR-0016 / ADR-0017 / ADR-0018 / ADR-0021 covering 4 of the 4 Stage-2-eligible domains.
- New column 12 (Stage 1 selection layer): captures the methane TDLAS + OGI selection ADRs (ADR-0022 + ADR-0023) + the pre-design ADR (ADR-0024) — first Stage-1-layer entries.

## Workstream status (refreshed)

| Workstream | 76th | 2026-06-15 | **2026-06-21** |
|---|---|---|---|
| **A** — Retroactive promotion reviews | ✓ CLOSED | Unchanged | Unchanged |
| **B** — Stage 2 framework ADRs | Open | ✓ CLOSED (framework axis) | Unchanged + extended (Stage 1 framework parity for methane via ADR-0019+0020) |
| **C** — Process control | ✓ CLOSED | Unchanged + Phase A | Unchanged |
| **D** — Proactive honesty trigger | Open | Unchanged | **EFFECTIVELY DEFERRED via ADR-0025** — agriculture is in stewardship; the workstream's primary actor (agriculture honesty pattern) is no longer actively pursued |
| **NEW E** — Strategic focus operationalization | n/a | n/a | ✓ **CLOSED 2026-06-21** — ADR-0025 + 6 card stewardship + INDEX refresh + this scorecard all landed in coherent same-day cluster |

## Methane stewardship-mode state (summarized)

ADR-0008 / ADR-0010 / ADR-0011 / ADR-0015 / ADR-0016 / ADR-0019 / ADR-0020 / ADR-0022 / ADR-0023 / ADR-0024 — 10 methane ADRs total. All in stewardship.

| Sensor type | Registry | Cards | Active investment | Preserved artifacts |
|---|---|---|---|---|
| Hyperspectral | `0.2.0-candidate` (AVIRIS-NG) | Stewardship callout added | ❌ ADR-0016 Stage 2 stays Proposed (pending real auth) | All training pipelines + eval harnesses |
| TDLAS | `0.1.0-scaffold` | Stewardship callout added | ❌ 77th defensive guard preserved; Option α (ADR-0024) preserved for reactivation | Contract reconciliation design ready when reactivated |
| OGI | `0.1.0-candidate` (synthetic-only) | Stewardship callout added | ❌ Synthetic generator + 2026-06-15 convention preserved | Synthetic candidate operational |

## Agriculture stewardship-mode state (summarized)

ADR-0005 / ADR-0006 / ADR-0014 / ADR-0018 — 4 agriculture ADRs total. All in stewardship. Plus the 10-architecture iteration arc per Phase 4 (37th-46th) — historical record; not actively iterated.

| Head | Registry | Cards |
|---|---|---|
| plant_counter | `0.2.0-candidate` (GWHD) | Stewardship callout added |
| crop_stress_segmenter | `0.1.0-candidate` (synthetic-only) | Stewardship callout added |
| weed_detector | `0.1.0-scaffold` | Stewardship callout added |

## Solar + substation in-focus state (forward-looking; not actively executed in this commit)

Per ADR-0025 §"Reallocated capacity targets", the following work surfaces are now the platform's investment priorities:

| Priority | Surface | Owner |
|---|---|---|
| 1 | Flight-ops vendor SDK (DJI MSDK most likely) | flight-ops agent |
| 2 | NERC CIP customer playbook | compliance agent |
| 3 | Solar Cand 6 per-tenant onboarding flow | backend + compliance + operator IT lead |
| 4 | Substation Cand 6 per-tenant DPA flow | backend + compliance + operator IT lead |
| 5 | Geo pipeline build-out (orthomosaic + tile pyramid + georeferencing) | geospatial agent |
| 6 | Customer-facing review UI | frontend agent |

This scorecard does NOT execute these — it documents them as the post-focus-pivot direction.

## ADR landscape snapshot (post-2026-06-21)

| Family | ADRs | Status |
|---|---|---|
| Stage 1 frameworks + selections + adoptions | 0001 (solar IRSAD) · 0006 (GWHD) · 0007 (substation AndrzejDD) · 0008 (methane multi-head) · 0011 (AVIRIS-NG) · 0019 (TDLAS framework) · 0020 (OGI framework) · 0022 (OGI selection deferred) · 0023 (TDLAS selection deferred) | Mixed; in-focus + stewardship per ADR-0025 |
| Architecture / pre-design | 0010 (methane heads) · 0024 (TDLAS contract reconciliation Option α) | Forward-design ADR family |
| Stage 2 frameworks | 0012 (solar) · 0013 (substation) · 0014 (agriculture) · 0015 (methane hyperspectral) | All Accepted (framework parity 4-of-4) |
| Stage 2 selections | 0016 (positive; methane hyperspectral) · 0017 (deferred; substation) · 0018 (deferred; agriculture) · 0021 (retrospective honest-negative; solar) | 4-of-4 domain selection-layer parity reached |
| **Platform-wide** | **0025 (strategic focus pivot)** | **Accepted; binding** |

## Honest scope reminder

**This scorecard is a snapshot, not a roadmap.** What's documented above is what existed as of 2026-06-21 commit `84c5d354..e220f8b7`. The actual customer-facing work (flight-ops SDK; NERC CIP playbook; per-tenant DPA flows; geo pipeline; review UI) lands in subsequent commits — not in this scorecard.

**ADR-0025 is binding for capacity allocation, not for capability.** The platform retains the ability to serve methane + agriculture customers. What changes is INVESTMENT.

**The 3rd scorecard (`platform-discipline-scorecard-2026-06-15.md`) is preserved as the prior-state historical record.** This 4th scorecard supersedes it on the dominant-theme axis but does not invalidate its matrix entries. Future scorecard authors: cite this 4th + cite the 3rd's matrix entries as the historical baseline.

**Stewardship mode is reversible.** A single supersession ADR opens active investment in either stewarded domain. The platform's discipline architecture preserves the artifacts; reactivation is days-not-months.

---

## Cross-references

- `docs/adr/ADR-0025-platform-focus-solar-substation.md` — the binding strategic-focus ADR.
- `docs/compliance/regulatory-threshold-audit-INDEX.md` — Phase 9 (2026-06-10 onward) is the authoritative reference for post-78 work + strategic-focus pivot landing.
- `docs/compliance/platform-discipline-scorecard-2026-06-15.md` — 3rd scorecard; superseded on the dominant-theme axis; matrix entries preserved as historical baseline.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md` — audit doc body (follow-ups 1-78); historical record.
- `ml/cards/oil_gas/methane/*.md` + `ml/cards/agriculture/*.md` — 6 model cards carrying stewardship status callouts.
- CLAUDE.md `## What this platform does` — four-domain framing remains technically accurate; ADR-0025 is the investment-prioritization layer atop the capability layer.
