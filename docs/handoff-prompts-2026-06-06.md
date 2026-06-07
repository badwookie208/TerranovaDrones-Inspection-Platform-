# Handoff prompts — 2026-06-06 checkpoint

Pickup prompts for the next Claude Code session. Each one is
self-contained and pastes cleanly into a fresh conversation; they
explicitly reference the in-repo scoping memos and project memory so
the model loads the right context up front.

This file captures the state of platform development at the close of
the 2026-06-06 session, which shipped 16 PRs (#92–#106) across three
arc closures, two arc advancements, one new arc opened, and five of
six unscoped customer-value items. The session also produced a
new-hire usability critique that drove the operator-wizard arc
(opened end-of-session as PR #106 = scoping memo + PR α together).

## State at this checkpoint

- **Camera-calibration arc** ✅ COMPLETE (#82-85).
- **YoY trend arc** ✅ COMPLETE (#89-91 + #93). Per-anomaly repeat
  persistence + XLSX 🔁 column + PDF/portal "Trend vs Prior
  Inspection" section all live.
- **Adaptive-assistant arc** ✅ COMPLETE (#94-98). Calibration
  narrator, in-panel Q&A, history persist/clear, per-anomaly
  deep-link.
- **SDK-shim arc** in flight: 4 of 6 PRs shipped (#86-88 + #99 +
  the post-SDK pipeline at #100; substation **+ solar** modality
  vendor matrices both closed end-to-end via flirpy + DJI). Two
  remain:
  - **PR δ' (FLIR Atlas fallback)** — conditional; ships only if a
    customer fleet surfaces a flirpy parse error.
  - **PR ε' (validation closeout + production gate)** — **blocked
    on Option C blackbody rig procurement (external, owner-side
    work)**.
- **Operator-wizard arc** in flight: 1 of 2 PRs shipped (#106; PR α
  + scoping memo + PR β polish partially bundled). Driven by the
  end-of-session new-hire usability critique that flagged the gate-
  fired-but-no-wizard-to-satisfy-it gap PR #105 introduced. See
  `docs/scoping/operator-wizard-arc-2026-06-06.md`. PR β
  follow-ups documented in the memo (operator docs page update;
  `PRE-FLIGHT-INTAKE-COMPLETED.toml.example`; `python -m tnv.wizard
  --help` polish) are small + can roll into the next arc.
- **2026-06-05 three-perspective evaluation — six unscoped
  customer-value items**:
  - ✅ anomaly clustering (#101)
  - ✅ per-anomaly QR codes (#102)
  - ✅ `tnv.delivery.cmms` webhook channel (#103)
  - ✅ radiometric provenance appendix (#104)
  - ✅ pre-flight gate + DJI Pilot 2 KMZ ingest (#105)
  - ⏳ SDK-shim PR ε' (same external blocker as above)

## How to use

Pick one prompt from the menu below based on what you want to work on.
Paste it as the first message in a fresh Claude Code session. The
prompts assume the working directory is the repo root.

If you don't know which to pick yet, use prompt 6 (the "look around"
prompt) first.

---

## 1. Wizard arc PR β polish (recommended; small follow-up to PR #106; closes the new-hire usability loop end-to-end)

```
Pick up PR β of the operator-wizard arc. PR α shipped in #106 — the
`python -m tnv.wizard preflight <site_dir>` CLI walks operators
through the paper PRE-FLIGHT-INTAKE form, validates IEC §6.2
thresholds, writes the [pre_flight_gate] + [acquisition] blocks
atomically. The gate-fired error message in tnv/preflight.py was
already updated as part of #106 to point at the wizard.

What's still open for PR β (small + mostly mechanical):

1. docs/operator/how-to-run.md — wizard is the primary path now;
   the manual TOML edit demotes to "advanced" section. Read the
   current page + identify the "filling out site.toml" section to
   restructure. Add an example wizard transcript.
2. customers/_template/PRE-FLIGHT-INTAKE-COMPLETED.toml.example —
   a fully-filled [pre_flight_gate] block example for operators
   who prefer copy-paste over interactive prompts. Mirror the
   schema in tnv/wizard/preflight.py:WizardAnswers.
3. python -m tnv.wizard --help polish — verify the argparse help
   text surfaces every subcommand cleanly; reserve room for future
   `site` / `customer` subcommands (the dispatcher in
   tnv/wizard/cli.py is already plural).

Read docs/scoping/operator-wizard-arc-2026-06-06.md (the "PR β —
Wizard discoverability + new-hire ergonomics" section). No new
load-bearing decisions. ~150 LOC + the docs commit + an example
file.

Branch: feat/terranova-wizard-pr-beta. Open as PR #107.
```

---

## 2. Mission-level `extraction.radiometric_inverted` emit for solar (small follow-up, high audit-trail value)

```
Pick up the solar mission-level extraction.radiometric_inverted audit
emit. PR γ.5 (SDK-shim, #99) wired the per-frame DJI binding into
thermography/extract/solar/rjpeg.py + plumbed distance_source labels
through frame_extractor_params for future aggregation; the actual
mission-level emit deferred to "when the solar detect pipeline that
calls extract_frame end-to-end is wired."

That pipeline now exists (PR #100 wired gsd + pose + quality flags +
yields SolarThermalExtraction). The emit is the small follow-up: at
the end of the solar detect run, aggregate per-frame distance_source
counts + vendor counts + per-pixel stats and emit
extraction.radiometric_inverted once with severity=info.

Read docs/scoping/sdk-shim-arc-2026-06-05.md (the "Other small
follow-ups surfaced by γ.5" + "Mission-level extraction.radiometric_
inverted emit for solar" bullets). Mirror substation's emit shape from
tnv/substation.py:659-689 — same payload fields (frame_count,
vendor_counts dict, planck_constants_sample, per_pixel_stats,
formula_version). Best-effort throughout — failures are caught + logged
so an audit-log write error never breaks the solar detect run.

No new audit event (extraction.radiometric_inverted is already in
KNOWN_EVENT_TYPES from substation). No drift-guard update needed unless
the solar payload adds keys substation doesn't carry.

Branch: feat/terranova-solar-radiometric-emit. Open as PR #107 (or
#108 if prompt 1 ships first).
```

---

## 3. Operator-wizard arc expansion — site bootstrap wizard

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
or substation + solar in v1? Recall feedback memory: hard-gate-
when-spec-says-block doesn't apply here, but small-bite-prs +
ask-before-code do.

Branch: scoping/operator-wizard-site-arc. Open as PR #107 (or #108
if prompts 1 / 2 ship first). Memo only.
```

---

## 4. Audit-log dashboard / queryability surface (medium scope; high compliance value)

```
Pick up an audit-log read surface. tnv.audit_log has emit + read_events
today but no operator-facing way to query "show me every
pipeline.preflight_gate_fired event in the last 30 days where
blocked=true" or "list all calibration.source_resolved events where
emissivity_source=iec_default" (the compliance-review queries the
2026-06-05 three-perspective evaluation flagged).

Investigate first: read tnv/audit_log.py end-to-end. Read the
radiometric provenance appendix (tnv/provenance.py from PR #104) to
see the current "build report from audit log" pattern. The dashboard
is the natural generalization — a CLI tool (or operator-panel screen)
that takes filter args + emits a structured report.

Read docs/scoping/ to confirm no existing memo scopes this. If not,
write a scoping memo at docs/scoping/audit-dashboard-arc-2026-06-07.md
before starting code — this is multi-PR scope (CLI surface + Qt panel
+ saved-query persistence likely).

Surface load-bearing decisions: (1) CLI-first vs panel-first;
(2) operator-self-serve vs compliance-engineer-only access; (3) export
formats (CSV / JSON / PDF); (4) saved-query persistence vs
fire-and-forget.

Branch: scoping/audit-dashboard. Open as PR #106 (memo only, no code).
```

---

## 5. Run an autonomous /loop session (recommended when picking off small unscoped items)

```
Run an autonomous loop session. Four small follow-ups are queued
that the 2026-06-06 session deferred:

(a) Mission-level extraction.radiometric_inverted emit for solar
    (handoff prompt #2 above).
(b) Wizard arc PR β polish (handoff prompt #1 above) — docs page
    update + .toml.example file + --help polish.
(c) tnv/exif_nuc.py spike-status removal in module docstring —
    PR γ.5 (#99) validated the candidate tags against M3T + M4T + H30T
    but the "spike status" framing is still in the file's narrative.
    One-line edit + a docstring update + test reading the new framing.
(d) Demo-bundle regeneration. The demo at sites/permian-demo-block-a-
    2026-05-18/ has been frozen since before PRs #101-#106 shipped;
    the customer-portal + inspection-report HTML are out of date +
    miss the radiometric provenance appendix from #104. Re-render
    with deterministic generated_at + commit as a single standalone
    PR (memory note: feedback-demo-drift-restore covers the
    discipline — this is the "explicit re-render is the PR's purpose"
    exception).

These are each ~20-150 LOC + tests, too small for separate review
cycles in isolation but worth shipping together as four sequential
small PRs. Read memory feedback-small-bite-prs to honor the one-PR-
per-concept rule even when shipping fast.

Start the autonomous loop. Each PR: branch, implement, test, restore
demo drift (except for demo-regen PR), commit, push, open PR, watch CI,
merge. Stop after all three are merged or when CI fails for a real
reason.
```

---

## 6. Look around first — survey current state + recommend next move

```
Survey the platform's current state + recommend what to do next.

Required reads:
- docs/handoff-prompts-2026-06-06.md (this file) — what shipped + what's
  open.
- docs/scoping/sdk-shim-arc-2026-06-05.md — only arc with open PRs;
  understand δ' / ε' status.
- Project memory (memory/MEMORY.md) — user context + validated work
  patterns + project state. The feedback memories are load-bearing
  for the rest of the session.
- git log --oneline --merges -25 — last 25 merges to see what's
  actually been shipping.

Then report back (under 400 words):
- One sentence summarizing platform state.
- Three concrete moves the next session could pick up, ranked by
  customer value / scope ratio.
- Any drift between the scoping memos + actual code (run a quick
  grep for "TODO:" or "XXX:" in tnv/ that's accumulated).
- One question for the platform owner if you genuinely need a
  decision before recommending.

Don't write any code in this session. Survey + report only.
```

---

## What I'd recommend for the next session

Prompt 1 (wizard arc PR β polish) is the lowest-risk highest-value
move — it closes the operator-wizard arc opened end-of-2026-06-06 +
finishes the new-hire usability work end-to-end. ~150 LOC + a docs
page edit + a `.toml.example` file. Ships in well under a session.

Prompt 5 (autonomous /loop on four small follow-ups) is the highest-
volume option — four sequential PRs shipped in one session would
clean up the post-PR-#106 backlog without taking on new scope. Bundles
prompt 1 + prompt 2 + two more housekeeping items.

Prompt 2 (mission-level radiometric emit for solar) is the next
single-PR move after the wizard arc closes — completes the solar
SDK-shim story end-to-end + closes the audit gap PR γ.5 deliberately
deferred.

Prompt 3 (site-bootstrap wizard scoping memo) is the right move if the
2026-06-06 session's PR α validated the wizard pattern in operator
feedback. Memo-only PR; defer code until the memo's decisions land.

Prompt 4 (audit-log dashboard arc) is the most-strategic move if
external review / customer compliance asks are imminent — materially
upgrades the platform's compliance posture but is multi-PR scope and
starts with a memo.

**Skip**: SDK-shim PR ε' (still blocked on external blackbody rig
procurement) and PR δ' (FLIR Atlas — conditional; no customer driver
yet).
