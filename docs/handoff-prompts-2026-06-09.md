# Handoff prompts — 2026-06-09 checkpoint (stewardship arc close-out)

Fresh checkpoint after the stewardship-mode enforcement arc
closed cleanly across two sessions
(2026-06-08 + 2026-06-09). Self-contained pickup prompts for
the next Claude Code session. Each pastes directly into a fresh
conversation and references the in-repo scoping memos + project
memory so the model loads the right context up front.

Supersedes `docs/handoff-prompts-2026-06-07.md` (which is
preserved for history). The next checkpoint should fork from
this one.

## What shipped between 2026-06-07 and 2026-06-09

| PR | Title | Shipped |
|---|---|---|
| #126 | Wizard-family rollup landing page | 2026-06-08 |
| #127 | SDK-shim ε' rig procurement check-in (memo) | 2026-06-08 |
| #128 | SDK-shim ε's rig-independent half (SDK-absent IEC validity gate) | 2026-06-08 |
| #129 | Operator-wizard arc memo stale-header refresh | 2026-06-08 |
| #130 | Stewardship-mode enforcement arc scoping memo | 2026-06-08 |
| #132 | Stewardship arc PR α (runtime emit + pytest marker + wizard NAICS callout) | 2026-06-08 |
| #133 | Stewardship arc PR β (operator docs landing page + cross-links) | 2026-06-09 |

**Stewardship-mode enforcement arc is now COMPLETE.** Six-layer
enforcement (ADR-0025 strategic + `pipeline.stewardship_mode_run`
event #39 + `@pytest.mark.stewardship` marker + customer-wizard
NAICS callout + `docs/operator/stewardship-mode.md` + model-card
annotations) so a future agent / platform owner has to
explicitly supersede ADR-0025 before adding new methane /
agriculture investment.

## State at this checkpoint

- **All shipped arcs:** camera-calibration (#82-85),
  YoY trend (#89-91 + #93), adaptive-assistant (#94-98),
  operator-wizard (#106 + #107 + #110), audit-log dashboard
  (#112-#116), site-bootstrap wizard (#117-#119), substation
  site-wizard (#120-#122), customer-onboarding wizard
  (#123-#125), **stewardship-mode enforcement (#130 + #132 +
  #133)**.
- **Operator-wizard family**: closed (all 4 scaffolders —
  preflight + customer + site + substation — plus the rollup
  landing page at #126).
- **SDK-shim arc**: 5 of 6 PRs shipped (#86-88, #99, #108,
  #128) + γ.5 (#108). Substation + solar vendor matrices both
  closed end-to-end via flirpy + DJI. Two remain:
  - **PR δ' (FLIR Atlas fallback)** — conditional; ships only
    if a customer fleet surfaces a flirpy parse error.
  - **PR ε' rig-dependent half (cross-vendor accuracy sweep +
    production-gate promotion + arc-closure memo)** — blocked
    on Option C blackbody rig procurement (status confirmed at
    #127: ordered / sourcing in progress; timeline open).
- **2026-06-05 three-perspective evaluation**: five
  customer-value items shipped (#101-#105); SDK-shim ε' is the
  only outstanding (same external blocker).

**No active arc.** Roadmap is genuinely quiet — the longest
multi-session arc cluster of the year just landed cleanly.

## How to use

Pick one prompt from the menu below. Paste it as the first
message in a fresh Claude Code session. The prompts assume
the working directory is the repo root.

If you don't know which to pick yet, use prompt 4 (the
"look around" survey).

---

## 1. SDK-shim ε' rig procurement check-in

```
Check the status of the blackbody rig procurement that gates
the rig-dependent half of PR ε' (SDK-shim arc closeout +
production gate promotion). External owner-side work last
confirmed at #127 (2026-06-08) as "ordered / sourcing in
progress, timeline open-ended".

Required reads:
- docs/scoping/sdk-shim-arc-2026-06-05.md (the "PR ε'"
  section + ε' rig-independent half close annotation).
- docs/scoping/sdk-shim-validation-data-plan.md.
- Project memory (memory/MEMORY.md).

Surface to the platform-owner via AskUserQuestion: (1) rig
status (ordered / in-transit / arrived / delayed); (2) any
change in the Option A/B/C sourcing decision; (3) revised
unblock timeline.

Don't write code. Update the scoping memo's status header if
inputs changed; otherwise close the session with a
"status-confirmed, ε' still blocked, no actions taken"
summary.

Branch: docs/sdk-shim-status-<date>. Open as PR only if the
memo updates.
```

---

## 2. Three-perspective evaluation refresh

```
Run a fresh three-perspective evaluation (customer-value /
engineering-quality / strategic-posture) of the platform now
that the stewardship arc has closed. The last evaluation was
2026-06-05 and surfaced six unscoped items (five shipped at
#101-#105; SDK-shim ε' still blocked).

Required reads:
- docs/scoping/three-perspective-evaluation-2026-06-05.md (if
  it exists; else any prior three-perspective doc).
- docs/handoff-prompts-2026-06-09.md (this file).
- Project memory (memory/MEMORY.md).
- git log --oneline --merges -40 — last 40 merges.
- docs/scoping/*-arc-*.md — every scoping memo.

Then write a new evaluation memo at
docs/scoping/three-perspective-evaluation-2026-06-09.md
covering: (1) what shipped since 2026-06-05 + the value each
ship delivered; (2) any new customer-value gaps surfaced by
the operator-wizard family + audit-dashboard + stewardship-
mode work; (3) updated three-prompt ranking of the next 2-3
ships.

Branch: scoping/three-perspective-eval-2026-06-09.
Memo-only PR.
```

---

## 3. Operator-docs sweep + style-consistency audit

```
The operator-facing docs grew significantly across 2026-06-07
through 2026-06-09 (audit-dashboard, customer-onboarding,
site-bootstrap, substation-bootstrap, wizard-family rollup,
stewardship-mode). Each landed with its own arc, so cross-
references + voice + ToC patterns may have drifted.

Required reads:
- docs/operator/*.md — all 8+ operator-facing docs.
- docs/handoff-prompts-2026-06-09.md (this file).

Survey: (1) consistent cross-reference shape across files
(every page has a "Related work" / "Cross-references" section,
back-links resolve); (2) consistent ToC depth (which pages
use H2 vs H3 anchors); (3) consistent code-block formatting
for CLI examples; (4) consistent ADR cite shape (full URL vs
relative path vs just the number); (5) operator-style voice
("you" vs "the operator" vs imperative).

Then ONE small follow-up PR if a meaningful inconsistency is
found (e.g. add a missing back-link, normalize CLI prompt
formatting). Skip if all surfaces look uniform.

Branch: docs/operator-style-audit-2026-06-09. Open PR only if
a real fix lands.
```

---

## 4. Look around first — survey current state + recommend next move

```
Survey the platform's current state + recommend what to do
next. The stewardship-mode enforcement arc just closed at #133
(2026-06-09); roadmap is quiet for the first time in weeks.

Required reads:
- docs/handoff-prompts-2026-06-09.md (this file).
- docs/scoping/stewardship-mode-arc-2026-06-08.md (most recent
  closed arc; understand the as-shipped reconciliation
  section).
- docs/scoping/sdk-shim-arc-2026-06-05.md (only arc with open
  PRs; understand δ' / ε' status).
- Project memory (memory/MEMORY.md).
- git log --oneline --merges -30.

Report (under 400 words):
- One-sentence platform-state summary.
- Three concrete moves the next session could pick up, ranked
  by customer-value / scope ratio.
- Any drift between the scoping memos + actual code (grep for
  TODO / XXX / FIXME in tnv/; check for memos with stale
  status headers).
- One question for the platform owner if you genuinely need a
  decision before recommending.

No code in this session. Survey + report only.
```

---

## What I'd recommend for the next session

**Prompt 4 (look-around survey)** is the right move when the
roadmap is this quiet — let the survey surface what's actually
worth picking up rather than committing to a path now.

**Prompt 2 (three-perspective evaluation refresh)** is the
right move if the platform owner wants a strategic-direction
checkpoint before any new arc. The last eval was 2026-06-05
and identified 6 items; with the arc cluster now closed, a
fresh evaluation will surface different gaps.

**Prompt 1 (SDK-shim ε' check-in)** is the right move only if
the rig procurement has materially progressed since #127. No-op
otherwise.

**Prompt 3 (operator-docs sweep)** is the smallest-scope tidy
follow-up — clears any drift before the next arc layers on
more docs.

**Skip**: SDK-shim PR ε' rig-dependent half (still blocked).
PR δ' (FLIR Atlas — conditional). New methane / agriculture
work (refuse per ADR-0025 + the now-shipped six-layer
enforcement surface).
