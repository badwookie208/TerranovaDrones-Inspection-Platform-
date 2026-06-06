# Handoff prompts — 2026-06-06 checkpoint

Pickup prompts for the next Claude Code session. Each one is
self-contained and pastes cleanly into a fresh conversation; they
explicitly reference the in-repo scoping memos and project memory so
the model loads the right context up front.

This file captures the state of platform development at the close of
the 2026-06-06 session, which shipped 14 PRs (#92–#105) across two
arc closures, two arc advancements, and five of six unscoped
customer-value items.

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

If you don't know which to pick yet, use prompt 5 (the "look around"
prompt) first.

---

## 1. Mission-level `extraction.radiometric_inverted` emit for solar (recommended; small follow-up, high audit-trail value)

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

Branch: feat/terranova-solar-radiometric-emit. Open as PR #106.
```

---

## 2. Customer-onboarding wizard polish (recommended if PRs feel small; ships customer-facing improvements)

```
Pick up the customer-onboarding wizard. The platform has a
customer-intake markdown template at customers/_template/CUSTOMER-INTAKE.md
+ a pre-flight intake form at customers/_template/PRE-FLIGHT-INTAKE.md
(referenced by PR #105). Both are paper-form-style markdown today.

Investigate: what's the gap between today's paper-form template and a
useful operator-facing onboarding flow? The pre-flight gate now refuses
to run analyze without [pre_flight_gate].checklist_completed = true —
the natural follow-up is a CLI or operator-panel wizard that walks the
operator through the form fields + writes the [pre_flight_gate] block
on completion.

Don't write code yet. First grep for existing wizard / onboarding /
intake flows under terranova_operator/screens/ and bin/. Read
docs/customer-onboarding-process.md to see the documented flow. Find
where the wizard hook would attach (likely terranova_operator/screens/
pipeline_panels/ or a new screens/preflight_wizard.py).

Then surface load-bearing decisions via AskUserQuestion before code:
(1) CLI tool vs Qt operator panel; (2) form-driven wizard vs free-edit
the markdown then auto-extract; (3) KMZ upload as part of the wizard
or separate ingest step.

Branch: feat/terranova-preflight-wizard. Open as PR #106 (or skip + try
prompt 1 if scope feels too open-ended).
```

---

## 3. Audit-log dashboard / queryability surface (medium scope; high compliance value)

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

## 4. Run an autonomous /loop session (recommended when picking off small unscoped items)

```
Run an autonomous loop session. Three small follow-ups are queued
that the 2026-06-06 session deferred:

(a) Mission-level extraction.radiometric_inverted emit for solar
    (handoff prompt #1 above).
(b) tnv/exif_nuc.py spike-status removal in module docstring —
    PR γ.5 (#99) validated the candidate tags against M3T + M4T + H30T
    but the "spike status" framing is still in the file's narrative.
    One-line edit + a docstring update + test reading the new framing.
(c) Demo-bundle regeneration. The demo at sites/permian-demo-block-a-
    2026-05-18/ has been frozen since before PRs #101-#105 shipped;
    the customer-portal + inspection-report HTML are out of date.
    Re-render with deterministic generated_at + commit as a single
    standalone PR (memory note: feedback-demo-drift-restore covers
    the discipline — this is the "explicit re-render is the PR's
    purpose" exception).

These are each ~20-50 LOC + tests, too small for separate review
cycles in isolation but worth shipping together as three sequential
small PRs. Read memory feedback-small-bite-prs to honor the one-PR-
per-concept rule even when shipping fast.

Start the autonomous loop. Each PR: branch, implement, test, restore
demo drift (except for demo-regen PR), commit, push, open PR, watch CI,
merge. Stop after all three are merged or when CI fails for a real
reason.
```

---

## 5. Look around first — survey current state + recommend next move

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

Prompt 1 (mission-level radiometric emit for solar) is the lowest-risk,
highest-immediate-audit-trail-value move. It's a small, well-scoped
follow-up that completes the solar SDK-shim story end-to-end + closes
the audit gap PR γ.5 deliberately deferred.

Prompt 4 (autonomous loop on three small follow-ups) is the highest-
volume option — three small PRs shipped in one session would clean up
the post-PR-#105 backlog without taking on new scope.

Prompt 3 (audit-log dashboard) is the most-strategic move if external
review / customer compliance asks are imminent — it materially upgrades
the platform's compliance posture but is multi-PR scope and starts
with a memo.

Don't tackle Prompt 2 (onboarding wizard) without first checking
whether the operator panel / pipeline_panels surface has churned —
that area moved fast in the adaptive-assistant arc (#94-98) and may
need a fresh look before deciding on scope.

**Skip**: SDK-shim PR ε' (still blocked on external blackbody rig
procurement) and PR δ' (FLIR Atlas — conditional; no customer driver
yet).
