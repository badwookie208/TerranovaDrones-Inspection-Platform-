# Handoff prompts — 2026-06-07 checkpoint (late session, post-loop)

> ⚠️ **Superseded 2026-06-09 by
> [`handoff-prompts-2026-06-09.md`](handoff-prompts-2026-06-09.md)**
> after the stewardship-mode enforcement arc closed at #133.
> This file is preserved for history. Pick prompts from the
> newer doc.


Pickup prompts for the next Claude Code session. Each one is
self-contained and pastes cleanly into a fresh conversation; they
explicitly reference the in-repo scoping memos and project memory so
the model loads the right context up front.

This file captures the state of platform development at the close of
the 2026-06-07 session, which shipped **4 PRs** in two phases:

**Phase 1** (session opening): PR #108 — the mission-level
`extraction.radiometric_inverted` emit follow-up for solar, deferred
at PR γ.5 of the SDK-shim arc.

**Phase 2** (autonomous /loop, late session): three small follow-ups
that the post-#108 backlog accumulated:
- **PR #109** — `tnv/exif_nuc.py` module-docstring spike-status closure.
- **PR #110** — operator-wizard arc PR β polish (gate-error message
  surfaces the wizard fix path; `docs/operator/how-to-run.md` adds a
  *Transcribe the pre-flight checklist* subsection; new
  `PRE-FLIGHT-INTAKE-COMPLETED.toml.example` reference; `python -m
  tnv.wizard --help` polish).
- **PR #111** — demo-bundle regeneration. Re-rendered the demo to
  pick up the template churn since the 2026-05-26 regen
  (#93 YoY panel, #101 clustering, #102 QR codes, #104 provenance
  appendix, #107 wizard schema).

**Net result**: the operator-wizard arc is **CLOSE-TO-COMPLETE** (all
3 originally-scoped PRs shipped); the SDK-shim arc has no remaining
open follow-ups outside δ' (conditional) and ε' (external blocker);
the demo bundle is current as of 2026-06-07. All four CI shards
shipped green first-try on #108, #110, #111; #109 needed one fix-up
commit when a docstring drift-guard test keyed on the old "Historical
spike framing" heading I'd renamed.

**Phase 3** (late-late session): **PR #112** — audit-log dashboard
arc scoping memo (`docs/scoping/audit-dashboard-arc-2026-06-07.md`).
Memo-only; 4 PRs planned. All 5 load-bearing decisions resolved via
AskUserQuestion before any code: **CLI-first** surface, **operator
self-serve + single-tenant default** access, **key=value CLI args**
in v1 (JMESPath deferred to v2), **TOML persistence** at
`config/audit_queries.toml` + `customers/<slug>/audit_queries.toml`,
**CSV + JSON** export (PDF deferred).

**Phase 4** (capping the session): **PR #113 → #116** — audit-log
dashboard arc **CLOSED**. Five PRs total (memo at #112 + α/β/γ/δ
at #113/#114/#115/#116):
- PR α (wedge): cross-site walker + JSON + `query` (+38 tests).
- PR β (ergonomic layer): saved-query TOML + CSV writer +
  `run`/`list-queries` + starter `config/audit_queries.toml`
  (+38 tests).
- PR γ (filter-expressivity): `--details.<path> <value>` nested-
  field filters with case-insensitive coercion + saved-query/CLI
  merge-override path (+34 tests).
- PR δ (arc closeout): `audit_dashboard.query_run` meta-audit
  event #38 at the new `<repo_root>/.audit/audit_log.jsonl`
  fleet-scope path + 90-day stale-tenant warning + operator docs
  page (+16 tests).

All five arc-level + seven per-PR load-bearing decisions resolved
via AskUserQuestion before any code; all four PRs clean first-try
CI green. **Cumulative dashboard surface: 126 tests across
walker/query/cli/saved_queries/csv/details_filter/meta_audit.**

**Phase 5** (2026-06-08 continuation): **PR #126 → #130** — five
more PRs across two arcs + standalone work:
- PR #126 — wizard-family rollup landing page (`docs/operator/
  wizard-family.md`); 230 lines indexing all four wizards.
- PR #127 — SDK-shim ε' rig procurement check-in. Owner confirmed
  blackbody rig **ordered / sourcing in progress**; scoping memo
  + project memory updated.
- PR #128 — SDK-shim ε's rig-independent half: SDK-absent IEC
  validity gate in `tnv.detect._run_detect_body`. New
  `_should_warn_missing_sdk_binding(source_type)` helper +
  `tests/test_detect_sdk_absent_gate.py` (5 end-to-end emit tests).
  Closes the audit-trail gap of ε' without waiting on the rig.
- PR #129 — stale operator-wizard arc memo header refresh ("in
  flight" → "✅ ARC COMPLETE"; PR β annotation).
- PR #130 — **stewardship-mode enforcement arc scoping memo**
  (`docs/scoping/stewardship-mode-arc-2026-06-08.md`). Memo-only;
  2 PRs planned. All four load-bearing decisions resolved via
  AskUserQuestion: **audit-log emit only** at runtime (event
  #38; existing operators unaffected), **`@pytest.mark.stewardship`
  marker** + drift-guard for new methane/agriculture test files,
  **`docs/operator/stewardship-mode.md`** landing page + cross-
  links, **NAICS-prefix-detection info callout** in
  `tnv.wizard customer`. Closes the platform-engineering
  enforcement gap for ADR-0025.

## State at this checkpoint

- **Camera-calibration arc** ✅ COMPLETE (#82-85).
- **YoY trend arc** ✅ COMPLETE (#89-91 + #93).
- **Adaptive-assistant arc** ✅ COMPLETE (#94-98).
- **Operator-wizard arc** ✅ COMPLETE (#106 + #107 + #110). All three
  originally-scoped PRs shipped — pre-flight gate wizard + KMZ
  auto-populate + discoverability polish.
- **SDK-shim arc**: 4 of 6 PRs shipped (#86-88 + #99) + γ.5's
  mission-level emit follow-up (#108). Substation + solar vendor
  matrices both closed end-to-end via flirpy + DJI. Two remain:
  - **PR δ' (FLIR Atlas fallback)** — conditional; ships only if a
    customer fleet surfaces a flirpy parse error.
  - **PR ε' (validation closeout + production gate)** — **blocked
    on Option C blackbody rig procurement (external, owner-side
    work)**.
- **2026-06-05 three-perspective evaluation — six unscoped items**:
  five customer-value items shipped (#101-#105); SDK-shim ε' is the
  one outstanding (same external blocker).
- **2026-06-07 small follow-ups**: all three shipped (#109 + #110
  + #111).

**No active arc.** Customer-onboarding wizard arc closed at #125
(memo #123 + PR α #124 + PR β #125); substation site-wizard
closed at #122; solar site-wizard closed at #119; audit-log
dashboard closed at #116. **The entire operator-wizard family
is now closed** — all three scaffolders (customer / site /
substation) shipped under the same coexist+deprecate posture
for the legacy `bin/tnv-new-*.ps1` scripts. SDK-shim arc still
has δ' (conditional) + ε' (external blocker) outstanding.

The roadmap is genuinely quiet for the first time today — see
the menu below for what the next session could pick up.

## How to use

Pick one prompt from the menu below based on what you want to work
on. Paste it as the first message in a fresh Claude Code session.
The prompts assume the working directory is the repo root.

If you don't know which to pick yet, use prompt 5 (the "look around"
prompt) first.

---

## 1. SDK-shim ε' rig procurement check-in ✅ STATUS CONFIRMED 2026-06-08 (PR #127)

Owner confirmed rig **ordered / sourcing in progress**. Q2
(A + C) unchanged. Timeline open-ended. Memo + project memory
updated. Re-check on a later session if ε' becomes load-bearing
for a customer commitment.

---

## 2. "Look around first" survey

```
Survey the platform's current state + recommend what to do
next. The whole operator-wizard family closed today (customer
at #125, substation at #122, solar at #119) so the roadmap is
quieter than it's been all session.

Required reads:
- docs/handoff-prompts-2026-06-07.md (this file).
- All `docs/scoping/*-arc-*.md` files (5+ closed arcs already).
- Project memory (memory/MEMORY.md) — user context + arc state.
- git log --oneline --merges -25 — last 25 merges.

Then report back (under 400 words):
- One sentence summarizing platform state.
- Three concrete moves the next session could pick up, ranked
  by customer value / scope ratio.
- Any drift between the scoping memos + actual code (run a
  quick grep for "TODO:" or "XXX:" in tnv/).
- One question for the platform owner if you genuinely need a
  decision before recommending.

Don't write any code in this session. Survey + report only.
```

---

## 3. Wizard-family rollup walkthrough ✅ SHIPPED (PR #126)

Landing page now lives at `docs/operator/wizard-family.md`.

---

## 2. Customer-onboarding wizard arc (scoping memo)

```
The third + final wizard candidate — `python -m tnv.wizard
customer`. The site-bootstrap arc closure left bin/tnv-new-
customer.ps1 still as the canonical path; the same audit-trail
and schema-completeness concerns apply (the customer profile
schema at customers/_template/customer.toml is 116 lines, 10
tables — far more than site.toml's 7 blocks).

Don't write code yet. First write the scoping memo at
docs/scoping/operator-wizard-customer-arc-2026-06-08.md.
Investigation: what does bin/tnv-new-customer.ps1 do today?
What's the full intake schema in customer.toml + CUSTOMER-
INTAKE.md? How does the wizard hand off to the site-bootstrap
wizard for the first inspection?

Surface load-bearing decisions: (1) single-session wizard or
multi-session (pause + resume the 30-45 min intake call)?
(2) salesperson-facing UX vs operator-facing? (3) integration
with the existing CUSTOMER-INTAKE.md markdown form?

Branch: scoping/operator-wizard-customer-arc. Open as PR #120.
Memo only.
```

---

## 2. Site-bootstrap wizard arc (alternative — operator-wizard arc expansion)

```
Expand the operator-wizard arc with a site-bootstrap wizard. The
arc's PR α / α.1 / β (PRs #106 / #107 / #110) validated the wizard
pattern in operator feedback; the natural next arc is
`python -m tnv.wizard site` — a wizard that replaces
bin/tnv-new-site.ps1 as the canonical site-creation path + writes
the full site.toml.

Don't write code yet. First write the scoping memo at
docs/scoping/operator-wizard-site-arc-2026-06-08.md following the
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
or substation + solar in v1? (4) site short_id generation —
operator-typed vs auto-generated from customer+date?

Branch: scoping/operator-wizard-site-arc. Open as PR #113. Memo only.
```

---

## 3. Thumbnail byte-stability cleanup (small follow-up surfaced by PR #111)

```
Pick up the demo-bundle thumbnail byte-stability cleanup. PR #111's
demo regen surfaced that scripts/regenerate_sample_report.py uses
`random.Random(hash(anomaly.id) & 0xFFFF)` to seed the synthetic
thumbnail generators; Python's `hash()` is per-process randomized
(PYTHONHASHSEED) so the PNG bytes differ between runs even when the
input data is identical.

Replace the `hash(anomaly.id)` seed with `int(hashlib.md5(
anomaly.id.encode()).hexdigest()[:8], 16)` so the seed is byte-
deterministic across runs. Re-regenerate the demo bundle to capture
the byte-stable snapshot.

Single-file change in scripts/regenerate_sample_report.py + the
deliverable bundle as a regen commit. ~5 LOC + 33 thumbnail PNGs +
HTML/portal/PDF refresh.

Branch: chore/terranova-thumbnail-byte-stability. Open as PR #112.
```

---

## 4. SDK-shim PR ε' rig procurement check-in

```
Check the status of the blackbody rig procurement that gates PR ε'
(SDK-shim arc validation closeout + production gate). This is
external owner-side work tracked in docs/scoping/sdk-shim-
validation-data-plan.md.

Read docs/scoping/sdk-shim-arc-2026-06-05.md (the "PR ε'" section)
+ docs/scoping/sdk-shim-validation-data-plan.md. Identify what
artifacts ε' needs from the platform-owner side (the blackbody rig
itself + Option C reference R-JPEGs + a tolerance-band agreement
per camera-family).

Then ask the platform-owner via AskUserQuestion: (1) rig procurement
status (ordered / arrived / blocked); (2) any change in the Option
A/B/C sourcing-plan decision; (3) timeline expectation for ε'
unblock.

Don't write code. Update the scoping memo's status header if any of
the inputs have changed; otherwise close the session with a
"status-confirmed, ε' still blocked, no actions taken" summary.

Branch: docs/sdk-shim-status-2026-06-08. Open as PR #112 only if
the memo updates.
```

---

## 5. Look around first — survey current state + recommend next move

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

---

## 6. Stewardship-mode enforcement arc PR α (RECOMMENDED next move)

```
Implement PR α of the stewardship-mode enforcement arc. Scoping
memo at docs/scoping/stewardship-mode-arc-2026-06-08.md (PR #130)
locks all four arc-level load-bearing decisions.

PR α ships three entangled surfaces:
1. New tnv/_stewardship.py helper (~50-80 LOC):
   STEWARDSHIP_DOMAINS frozenset; STEWARDSHIP_NAICS_PREFIXES;
   is_stewardship_domain(); is_stewardship_naics();
   emit_stewardship_mode_run() wrapper around tnv.audit_log.emit.
2. tnv/methane.py + tnv/agriculture.py orchestrators gain one
   call to emit_stewardship_mode_run after the existing
   pipeline.run_started emit. New event:
   pipeline.stewardship_mode_run (#38) added to
   tnv/audit_log.py:KNOWN_EVENT_TYPES + drift-guard in
   tests/test_invariants.py.
3. New @pytest.mark.stewardship marker registered in
   conftest.py pytest_configure + drift-guard at
   tests/test_stewardship_marker_discipline.py: walks
   tests/test_methane*.py + tests/test_agriculture*.py + fails
   if new files lack the marker (existing files grandfathered
   via _EXISTING_STEWARDSHIP_TEST_FILES allowlist captured at
   this PR's commit).
4. tnv/wizard/customer.py _collect_answers gains a NAICS-prefix
   check at the naics prompt; surfaces a one-line info callout
   if the typed value matches stewardship prefixes (no block,
   no customer.toml impact).

Tests: ~25-30 in tests/test_stewardship.py (new module) +
3-5 in tests/test_wizard_customer.py (NAICS callout matrix).
Coverage: domain classifier matrix; NAICS classifier matrix;
emit fires on stewardship pipelines / silent on solar/substation;
pytest-marker drift-guard round-trip; wizard NAICS callout.

Surface PR-level open questions via AskUserQuestion before code:
- Emit cardinality (per-run vs per-process; lean: per-run).
- Allowlist freezing strategy (snapshot vs dynamic; lean:
  snapshot).
- NAICS classifier scope (prefix vs exact-code; lean: prefix).

Branch: feat/terranova-stewardship-mode-enforcement. Open as
PR #131.
```

---

## 7. Stewardship-mode enforcement arc PR β

```
Land PR β of the stewardship-mode enforcement arc (after PR α
ships). Scoping memo at
docs/scoping/stewardship-mode-arc-2026-06-08.md.

PR β ships the docs visibility layer:
1. NEW docs/operator/stewardship-mode.md (~150-200 lines).
   Sections: Quick summary (cites ADR-0025); Affected pipelines
   (tnv.methane + tnv.agriculture); Existing-operator posture;
   What changes for new investment (the four ADR-0025 "No
   new..." rules); Reactivation path (supersession ADR template);
   Audit-trail visibility (pipeline.stewardship_mode_run query
   example using the audit-dashboard PR γ --details.<path>
   filter); Cross-references.
2. Top-of-file callout in docs/operator/how-to-run.md.
3. Cross-reference in docs/operator/wizard-family.md "Related
   work" section.
4. ~5 drift-guards in tests/test_stewardship_mode_docs.py:
   page exists, carries the canonical event name, cites
   ADR-0025, lists both stewardship domains, back-links resolve.

Open Q for PR β start: how-to-run.md callout placement (top-of-
file banner vs per-domain pipeline section; lean: top-of-file).

Branch: docs/terranova-stewardship-mode-docs. Open as PR #132.
Closes the arc.
```

---

## What I'd recommend for the next session

The stewardship-mode enforcement arc just got scoped at PR #130.
**Prompt 6 (PR α) is the recommended next move** — closes the
platform-engineering enforcement gap for ADR-0025 (the strategic-
focus pivot from 2026-06-21), takes ~1 session, and unblocks
PR β as the close-out. All four arc-level load-bearing decisions
already resolved at memo time so PR α starts with only three
small open scope questions (all "lean toward the recommendation"
tier).

Prompt 7 (PR β) follows immediately after PR α ships — mechanical
docs PR; closes the arc.

Prompt 2 (look-around survey) is the right move if the platform
owner wants a quick state snapshot before picking; the roadmap
has gotten busier since the 2026-06-07 close so a survey could
help orient.

**Skip**: SDK-shim PR ε' rig-dependent half (still blocked on
external rig procurement; status confirmed at #127). PR δ'
(FLIR Atlas — conditional; no customer driver yet).
