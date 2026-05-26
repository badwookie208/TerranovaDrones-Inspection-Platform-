# Platform discipline scorecard — 2026-05-28

After 65 audit follow-ups and the 64th-follow-up establishing the 5th platform honesty pattern (honest-negative + diagnostic-retention) + the 65th-follow-up's M5 reviewer-gate gap finding, this scorecard takes stock of where each domain stands on each platform discipline. Built as part of the 66th audit follow-up.

The scorecard surfaces a **systemic** finding visible only when looking across domains: three of four `-candidate` promotions shipped without explicit promotion-time reviewer passes. Yesterday's retroactive review on solar's 64th commit corrected one instance; the other three are open.

## Discipline columns

| # | Column | What it means |
|---|---|---|
| 1 | Stage 1 ADR | Dataset-selection ADR exists in `docs/adr/` |
| 2 | License verbatim verified | License text quoted from host page in the ADR (ADR-0008 §Criterion 3) |
| 3 | Phase A inspection | File-format check BEFORE bulk download (Stanford-withdrawal discipline) |
| 4 | Scaffold reviewer pass | `docs/reviews/<domain>-scaffold-review-*.md` exists |
| 5 | Candidate shipped | `<head>-0.2.0-candidate.pt` (or analogue) committed |
| 6 | **Candidate-promotion reviewer pass** | Did the promotion-time code (training script, eval scripts, candidate .pt, model card update) get an explicit reviewer pass? Working agreement #7 |
| 7 | Cross-distribution held-out eval | Cross-team / cross-instrument / cross-sample held-out documented |
| 8 | Honesty patterns triggered | Withdrawals, qualitative-only evals, honest-negatives encountered + documented |
| 9 | Stage 2 framework ADR | Multi-candidate Stage 2 enumeration ADR (analogous to ADR-0012 for solar) |
| 10 | Stage 2 architecture revision attempted | Any attempted improvement over the Stage 1 candidate, documented as candidate or diagnostic |

## Domain × discipline matrix

| Domain | 1 ADR | 2 License | 3 Phase A | 4 Scaffold review | 5 Candidate | 6 **Promotion review** | 7 Held-out | 8 Honesty patterns | 9 Stage 2 framework | 10 Stage 2 revision |
|---|---|---|---|---|---|---|---|---|---|---|
| **Solar** | ✓ ADR-0001 | ✓ MIT verbatim | n/a (pre-discipline) | ✓ 2026-05-22 | ✓ `hotspot_unet-0.2.0-candidate.pt` | ✓ **RETROACTIVE (65th)** | ✓ 59th + 63rd | honest-negative (64th) | ✓ ADR-0012 (62nd) | ✓ 0.3.0a-diagnostic (64th) |
| **Methane** | ✓ ADR-0011 (supersedes 0009) | ✓ CC0 ORNL DAAC | ✓ ADR-0011 Step 1 (Stanford withdrawal lesson) | ✓ 2026-05-20 | ✓ `hyperspectral_plume_detector-0.2.0-candidate.pt` | ❌ **MISSING** | ✓ 57th (EMIT V002) | withdrawal (ADR-0009 → 0011) | ✓ ADR-0008 framework | ❌ not attempted |
| **Agriculture** | ✓ ADR-0006 (GWHD) | ✓ CC-BY 4.0 | n/a (pre-discipline) | ✓ 2026-05-22 | ✓ `plant_counter-0.2.0-candidate.pt` | ❌ **MISSING** | ✓ 58th (train.csv cross-team) | none triggered | ❌ no analogue | ❌ not attempted |
| **Substation** | ✓ ADR-0007 (AndrzejDD) | ✓ Apache-2.0 | n/a (pre-discipline) | ✓ 2026-05-22 | ✓ `component_classifier-0.2.0-candidate.pt` | ❌ **MISSING** | ✓ 60th (test.zip cross-split) | rejection (Roboflow 61st) | ❌ no analogue | ❌ not attempted |

## Systemic findings

### Finding 1 — Candidate-promotion reviewer gap is SYSTEMIC, not one-off

Column 6 shows 3 of 4 domains shipped their Stage 1 -candidate without an explicit reviewer pass. Yesterday's 65th follow-up corrected the solar instance retroactively. The same gap exists for:

| Commit | Domain | What landed without reviewer | Risk class |
|---|---|---|---|
| `f2a99509` (ADR-0011) | Methane | `hyperspectral_plume_detector-0.2.0-candidate` + AVIRIS-NG adapter + 4 training scripts | Same as solar 64th: trainer + adapter + checkpoint promotion logic |
| `e8bce4b9` | Substation | `component_classifier-0.2.0-candidate` + IRT8000+AndrzejDD adapter + training script | Same shape; component classifier is a 10-class head with different promotion criteria |
| `e26d78be` (initial) | Agriculture | `plant_counter-0.2.0-candidate` + density-map regression + GWHD eval | Same shape; density-regression promotion criteria differ from segmentation heads |

These three were exercises of the same code-shape that triggered M1-M4 findings on solar yesterday (hardcoded class tuples, eval-side state-dict assumptions, gate-aware selection logic, documentation-claim accuracy). Likelihood that those three commits have ZERO of the same defects is low; likelihood that they have at least one Major-tier finding each is moderate.

### Finding 2 — Stage 2 framework asymmetry

Column 9 shows only solar has an ADR-0012-style multi-candidate Stage 2 enumeration framework. The other three domains have a Stage 1 ADR + (in methane's case) a multi-revision Stage 1 lineage, but no documented Stage 2 plan. This means the four domains' discipline maturity is asymmetric: solar is one step ahead on the Stage 1 → Stage 2 progression.

### Finding 3 — Stage 2 architecture revision asymmetry

Column 10: only solar attempted a Stage 2 architecture revision (the class-aware aux-head). That attempt yielded the 5th honesty pattern (honest-negative + diagnostic-retention). The other three domains have not exercised this discipline pattern yet, so their teams don't have the precedent for "what does an honest negative look like in OUR domain?"

### Finding 4 — Honesty-pattern asymmetry

Column 8 shows uneven distribution of the 5 honesty patterns:
1. **Honest withdrawal**: triggered in methane (ADR-0009 → ADR-0011); NOT yet triggered in solar / agriculture / substation
2. **Phase A inspection**: triggered in methane (Stanford withdrawal lesson); now universal discipline
3. **License verbatim verification**: triggered in substation (Roboflow rejection); universal discipline
4. **Qualitative-only eval (no fabricated metrics)**: triggered in solar (Mendeley 63rd)
5. **Honest-negative + diagnostic-retention**: triggered in solar (Stage 2 64th)

Agriculture has NOT triggered any honesty pattern as primary actor. That's not because agriculture's discipline is weaker — it's because GWHD's CC-BY 4.0 + cleanly-labeled cross-team structure cooperated with the platform's discipline. Future agriculture workstreams may not be so cooperative.

## Recommended workstreams

In priority order:

### A. Three retroactive candidate-promotion reviewer passes (HIGH priority)

Run reviewer agent on `f2a99509`, `e8bce4b9`, and `e26d78be` against the same prompt template used yesterday on `1b16d5b1`. Expected findings: at minimum, the M2-M4 class of issues (hardcoded constants, state-dict assumptions, gate consistency) repeated across the three. Each finding gets a documented fix; the audit-doc gets a 67-69th follow-up entry per domain.

**Cost estimate**: 3 reviewer agents × ~80k tokens each = ~240k tokens. Multi-step.

**Decision criterion**: do this if the user's session budget allows. The systemic gap is real and the longer it stays open the more it compounds.

### B. Stage 2 framework ADRs for the three other domains (MEDIUM priority)

Author ADR-0012-analogues for methane, agriculture, and substation. Each ADR enumerates 4-6 candidate datasets (with license verification + Phase A inspection per candidate) for Stage 2 cv-ml advancement of that domain's head.

**Cost estimate**: ~3 ADRs × ~20k tokens each = ~60k tokens. Lower than A.

**Decision criterion**: do this if A isn't actionable. It plants the seed for future Stage 2 work even without running the work itself.

### C. Process control for future reviewer-gate compliance (LOW priority but durable)

Options (in order of fewer-side-effects → more):
1. **Audit-doc template** — every follow-up that introduces a `-candidate` includes a "reviewer pass: <docs/reviews/path>" line. Pure documentation discipline.
2. **CONTRIBUTING.md checklist** — explicit pre-PR checklist including reviewer.
3. **`.git/hooks/pre-push`** — abort push if any new `*-candidate.pt` is staged without a corresponding `docs/reviews/` entry in the same branch.
4. **GitHub PR template** — checkbox UI; only works if PR-flow is enforced (the current solo-dev pattern bypasses it).

**Decision criterion**: pick #1 + #2 unless the workstream is going multi-developer; defer #3/#4. The 5-pattern honesty framework + per-follow-up documentation discipline is itself the load-bearing control.

### D. Trigger one honesty pattern proactively in agriculture or substation (LOW priority)

Run a cross-team eval on agriculture or substation that's structurally expected to FAIL the promotion threshold (i.e., qualitative-only, no labels available, etc.). The point is to exercise the discipline-pattern muscle in domains that haven't yet had to.

**Cost estimate**: ~50k tokens per domain. Yields cross-team eval evidence + documented honesty-pattern trigger.

**Decision criterion**: ad hoc — useful only if a specific candidate corpus is available.

## What this scorecard is NOT

- It is NOT a regulatory artifact. The compliance side is owned by the `compliance` agent and lives in the regulator-threshold audit document.
- It is NOT a metrics scorecard. The four heads' actual performance numbers live in their model cards.
- It is NOT a roadmap. It's a snapshot of platform discipline state as of 2026-05-28.
- It is NOT a substitute for running the recommended workstreams. The matrix surfaces gaps; closing them is separate work.

## Snapshot caveats

- Date: 2026-05-28 (simulated; current actual workstream date).
- Audit-doc follow-up count: 65 closed, 66th in flight (this scorecard).
- Last commit on `main`: `f406a745` (65th follow-up retroactive fixes).
- Reviewer-pass evidence basis: `docs/reviews/` files (scaffold-time, 4 of 4 present) + commit-message search (only `f406a745` mentions reviewer for candidate-promotion-time).
- Honesty-pattern evidence basis: 5 documented in `docs/compliance/regulatory-threshold-audit-2026-05-22.md` follow-ups 47, 49, 61, 63, 64.

## Cross-references

- 65th follow-up — M5 finding that motivated this scorecard.
- 64th follow-up — established the 5th honesty pattern.
- ADR-0012 — solar Stage 2 framework, the model for column 9.
- `docs/reviews/methane-scaffold-review-2026-05-20.md` — exemplar of scaffold-time reviewer output (2 critical findings caught).
- Memory: `honest_negative_diagnostic_retention.md` — codifies the 5th pattern across sessions.
