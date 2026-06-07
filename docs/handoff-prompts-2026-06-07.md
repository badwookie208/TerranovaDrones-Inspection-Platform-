# Handoff prompts — 2026-06-07 checkpoint

Pickup prompts for the next Claude Code session. Each one is
self-contained and pastes cleanly into a fresh conversation; they
explicitly reference the in-repo scoping memos and project memory so
the model loads the right context up front.

This file captures the state of platform development at the close of
the 2026-06-07 session, which shipped PR #108 — the mission-level
`extraction.radiometric_inverted` emit follow-up for solar, deferred
at PR γ.5 of the SDK-shim arc. With #108 in, **the SDK-shim arc has
no remaining open follow-ups outside PR δ' (conditional FLIR Atlas
fallback) and PR ε' (production-gate closeout, blocked on blackbody
rig procurement)** — both external-blocker / future-driver work.

## State at this checkpoint

- **Camera-calibration arc** ✅ COMPLETE (#82-85).
- **YoY trend arc** ✅ COMPLETE (#89-91 + #93).
- **Adaptive-assistant arc** ✅ COMPLETE (#94-98).
- **SDK-shim arc**: 4 of 6 PRs shipped (#86-88 + #99) + γ.5's
  mission-level emit follow-up (#108). Substation + solar vendor
  matrices both closed end-to-end via flirpy + DJI. Two remain:
  - **PR δ' (FLIR Atlas fallback)** — conditional; ships only if a
    customer fleet surfaces a flirpy parse error.
  - **PR ε' (validation closeout + production gate)** — **blocked
    on Option C blackbody rig procurement (external, owner-side
    work)**.
- **Operator-wizard arc**: 2 of 2 originally-scoped PRs shipped
  (#106 PR α + #107 PR α.1). Remaining PR β polish items (operator
  docs page update; `PRE-FLIGHT-INTAKE-COMPLETED.toml.example`;
  `python -m tnv.wizard --help` summary) are small + cosmetic.
- **2026-06-05 three-perspective evaluation — six unscoped items**:
  five customer-value items shipped (#101-#105); SDK-shim ε' is the
  one outstanding (same external blocker).
- **Post-#108 small follow-ups remaining**:
  - Wizard arc PR β polish (docs + `.toml.example` + `--help` text).
  - `tnv/exif_nuc.py` module-docstring spike-status removal.
  - Demo-bundle regeneration (the 2026-05-18 bundle is now ~8 PRs
    out of date; missing radiometric provenance appendix from #104,
    KMZ-populated `[flight]` schema from #107, and the solar emit
    payload from #108).

## How to use

Pick one prompt from the menu below based on what you want to work
on. Paste it as the first message in a fresh Claude Code session.
The prompts assume the working directory is the repo root.

If you don't know which to pick yet, use prompt 6 (the "look around"
prompt) first.

---

## 1. Wizard arc PR β polish (small follow-up; closes the new-hire usability loop cosmetically)

```
Pick up PR β of the operator-wizard arc. PR α (#106) + PR α.1 (#107)
shipped the wizard end-to-end with KMZ auto-populate + confirm-before-
write. PR α.1 closed the top two friction points from the new-hire
critique. PR β is the remaining cosmetic polish:

1. docs/operator/how-to-run.md — wizard is the primary path now;
   the manual TOML edit demotes to "advanced" section. Add an
   example wizard transcript showing the KMZ auto-populate flow.
2. customers/_template/PRE-FLIGHT-INTAKE-COMPLETED.toml.example —
   fully-filled [pre_flight_gate] + [acquisition] + [flight] block
   example. Mirror the schema in tnv/wizard/preflight.py.
3. python -m tnv.wizard --help polish — verify the argparse help
   text surfaces every subcommand cleanly.

Read docs/scoping/operator-wizard-arc-2026-06-06.md (the "PR β —
Wizard discoverability + new-hire ergonomics" section). No new
load-bearing decisions. ~150 LOC + the docs commit + an example
file.

Branch: feat/terranova-wizard-pr-beta. Open as PR #109.
```

---

## 2. Operator-wizard arc expansion — site bootstrap wizard

```
Expand the operator-wizard arc with a site-bootstrap wizard. PR α
(#106) shipped the pre-flight gate wizard; the natural next arc
(separate from PR β polish) is `python -m tnv.wizard site` —
a wizard that replaces bin/tnv-new-site.ps1 as the canonical
site-creation path + writes the full site.toml.

Don't write code yet. First write the scoping memo at
docs/scoping/operator-wizard-site-arc-2026-06-07.md following the
established arc-memo template. The investigation half:

- What does bin/tnv-new-site.ps1 do today? Read it + identify the
  fields it asks for.
- What fields in site.toml does a fresh site need? Read
  customers/_template/CUSTOMER-INTAKE.md + cross-reference with
  the test fixture schemas in tests/test_analyze.py + sites/*.
- How does the customer slug get resolved? Walk through
  customers/<slug>/customer.toml + the customer-onboarding flow
  documented in docs/customer-onboarding-process.md.

Surface load-bearing decisions via AskUserQuestion: (1) replace
bin/tnv-new-site.ps1 or coexist? (2) interactive prompt or
form-driven config file? (3) per-vertical scope — solar only first,
or substation + solar in v1?

Branch: scoping/operator-wizard-site-arc. Open as PR #109. Memo only.
```

---

## 3. Audit-log dashboard / queryability surface (medium scope; high compliance value)

```
Pick up an audit-log read surface. tnv.audit_log has emit + read_events
today but no operator-facing way to query "show me every
pipeline.preflight_gate_fired event in the last 30 days where
blocked=true" or "list all calibration.source_resolved events where
emissivity_source=iec_default" or "show every solar mission's
distance_source_counts to spot fleets running without intake-supplied
distance" (PR #108's payload just landed). The dashboard is the
natural generalization — a CLI tool (or operator-panel screen) that
takes filter args + emits a structured report.

Read tnv/audit_log.py end-to-end first. Read the radiometric provenance
appendix (tnv/provenance.py from PR #104) for the current "build report
from audit log" pattern.

Read docs/scoping/ to confirm no existing memo scopes this. If not,
write a scoping memo at docs/scoping/audit-dashboard-arc-2026-06-07.md
before starting code — this is multi-PR scope (CLI surface + Qt panel
+ saved-query persistence likely).

Surface load-bearing decisions: (1) CLI-first vs panel-first;
(2) operator-self-serve vs compliance-engineer-only access; (3) export
formats (CSV / JSON / PDF); (4) saved-query persistence vs
fire-and-forget.

Branch: scoping/audit-dashboard. Open as PR #109 (memo only, no code).
```

---

## 4. Demo-bundle regeneration (housekeeping; standalone PR)

```
Regenerate sites/permian-demo-block-a-2026-05-18/deliverable/. The
demo bundle has been frozen since before PRs #101-#108 shipped; the
customer-portal + inspection-report HTML are out of date and miss:

- the anomaly clustering from #101
- the per-anomaly QR codes from #102
- the CMMS webhook channel from #103
- the radiometric provenance appendix from #104
- the wizard-populated [flight] block schema from #107
- the solar mission-level extraction.radiometric_inverted emit
  from #108

Re-render with deterministic generated_at + commit as a single
standalone PR. Memory note: feedback-demo-drift-restore covers
the discipline that incidental drift gets reverted — this PR is
the documented exception where explicit re-render IS the purpose.

Branch: chore/terranova-demo-bundle-regen-2026-06-07. Open as PR
#109 (or later if other prompts ship first).
```

---

## 5. `tnv/exif_nuc.py` spike-status module-docstring removal (trivial)

```
PR γ.5 (#99) validated tnv/exif_nuc.py's candidate tags against M3T
+ M4T + H30T fixtures + closed the spike. The module narrative still
carries the original "spike status" framing in the docstring; the
per-candidate annotations were updated in γ.5 but the top-of-file
narrative wasn't. Update the module docstring to say "Validated
against M3T + M4T + H30T" instead of "spike-status"; preserve
historical context as a trailing note. One-line edit + a docstring
update + a tiny test reading the new framing.

Branch: chore/terranova-exif-nuc-spike-closeout. Open as PR #109
(or later).
```

---

## 6. Run an autonomous /loop session (recommended when picking off small unscoped items)

```
Run an autonomous loop session. Three small follow-ups are queued
that the 2026-06-07 session deferred:

(a) Wizard arc PR β polish (handoff prompt #1 above) — docs page
    update + .toml.example file + --help polish.
(b) tnv/exif_nuc.py spike-status module-docstring removal (handoff
    prompt #5 above) — one-line edit + docstring update.
(c) Demo-bundle regeneration (handoff prompt #4 above). The demo
    is ~8 PRs behind; re-render with deterministic generated_at.

These are each ~20-150 LOC + tests, too small for separate review
cycles in isolation but worth shipping together as three sequential
small PRs. Read memory feedback-small-bite-prs to honor the one-PR-
per-concept rule even when shipping fast.

Start the autonomous loop. Each PR: branch, implement, test, restore
demo drift (except for demo-regen PR), commit, push, open PR, watch
CI, merge. Stop after all three are merged or when CI fails for a
real reason.
```

---

## 7. Look around first — survey current state + recommend next move

```
Survey the platform's current state + recommend what to do next.

Required reads:
- docs/handoff-prompts-2026-06-07.md (this file) — what shipped +
  what's open.
- docs/scoping/sdk-shim-arc-2026-06-05.md — only arc with open PRs;
  understand δ' / ε' status.
- Project memory (memory/MEMORY.md) — user context + validated work
  patterns + project state.
- git log --oneline --merges -25 — last 25 merges.

Then report back (under 400 words):
- One sentence summarizing platform state.
- Three concrete moves the next session could pick up, ranked by
  customer value / scope ratio.
- Any drift between the scoping memos + actual code.
- One question for the platform owner if you genuinely need a
  decision before recommending.

Don't write any code in this session. Survey + report only.
```

---

## What I'd recommend for the next session

Prompt 6 (autonomous /loop on three small follow-ups) is the
highest-volume option — three sequential PRs shipped in one session
would clear the post-#108 backlog without taking on new scope.
Bundles prompts 1 + 4 + 5.

Prompt 3 (audit-log dashboard arc) is the most-strategic move if
external review / customer compliance asks are imminent — materially
upgrades the platform's compliance posture and #108's new
`distance_source_counts` payload is exactly the kind of query a
fleet-compliance dashboard would surface. Multi-PR scope; starts with
a memo.

Prompt 2 (site-bootstrap wizard scoping memo) is the right move if
PR α + PR α.1 validated the wizard pattern in operator feedback
strongly enough to expand the arc. Memo-only PR.

Prompt 1 (wizard arc PR β polish) is the lowest-priority polish item
— PR α.1's KMZ auto-populate already closed the bulk of the new-hire
friction.

**Skip**: SDK-shim PR ε' (still blocked on external blackbody rig
procurement) and PR δ' (FLIR Atlas — conditional; no customer driver
yet).
