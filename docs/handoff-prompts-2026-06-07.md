# Handoff prompts — 2026-06-07 checkpoint (late session, post-loop)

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

**Active arc**: substation site-wizard. Memo at #120; PR α (the
`python -m tnv.wizard substation` interactive wizard) is the
natural next session — see prompt 1 below.

## How to use

Pick one prompt from the menu below based on what you want to work
on. Paste it as the first message in a fresh Claude Code session.
The prompts assume the working directory is the repo root.

If you don't know which to pick yet, use prompt 5 (the "look around"
prompt) first.

---

## 1. Substation site-wizard arc — PR α (interactive wizard)

```
Pick up PR α of the substation site-wizard arc. The scoping memo
at docs/scoping/operator-wizard-substation-arc-2026-06-07.md
(PR #120) shipped all 3 load-bearing decisions: separate
`tnv.wizard substation` subcommand, always-ask NERC CIP with
customer.toml default in brackets, single canonical defaults
for v1.

Read the memo's PR α section first (~lines 200-260) for the
concrete shape:

  tnv/wizard/_common.py            (~50-80 LOC — extract
                                    derive_short_id /
                                    derive_location_id /
                                    _slugify / _ask_* helpers
                                    from site_defaults.py +
                                    site.py; solar wizard's
                                    imports update accordingly)
  tnv/wizard/substation.py         (~350-450 LOC; SubstationAnswers
                                    dataclass + _project_to_toml
                                    + run_wizard mirroring site.py
                                    shape but covering 5 blocks +
                                    per-modality dispatch)
  tnv/wizard/substation_defaults.py (~80-120 LOC; single canonical
                                    defaults per Q3 + the NERC CIP
                                    safety-prompt text + enum
                                    validation)
  tnv/wizard/cli.py edit           (~50 LOC; `substation`
                                    subcommand with --customer-slug
                                    / --bay-id / --voltage-level-kv
                                    / --modality flags)

Question flow: [site] (name, location, CRS; capacity_mw=0) →
[customer] cascade summary → [flight] (date, pilot, pilot_credential,
aircraft; no altitude/GSD/overlap — substation flights are bay-
level ground inspection) → [substation] (voltage_level_kv,
bay_id, modality, NERC CIP classification WITH SAFETY PROMPT) →
[substation.ambient] (6 environmental fields) →
[substation.load_context] (5 SCADA fields) →
[substation.calibration] (4 base + 2 thermal-only) →
[substation.<modality>] (per-modality paths) →
confirm-before-write.

Surface PR α's two open scope questions via AskUserQuestion
before code:

  Q1 — NERC CIP safety-prompt verbosity:
    (a) full ~6-line verbatim text including 'DO NOT FLIP TO
        public WITHOUT...'
    (b) abbreviated 2-line summary + --show-nerc-help flag
    (c) two-stage prompt: ask modality+bay first; separate
        confirmation step requires operator to type the full
        four-letter classification (recommended — friction at
        the safety gate is the right tradeoff)

  Q2 — modality default behavior:
    (a) default to thermal_radiometric without asking; offer
        --modality flag for the others
    (b) always ask with thermal_radiometric as the prompt
        default (recommended — operators bootstrap UV+thermal
        sorties back-to-back; asking surfaces dispatch without
        meaningful friction)

Audit-event extension: operator.wizard_completed (event #37)
gains wizard_kind=substation — same reserved-string list as
'site' from the solar arc; no KNOWN_EVENT_TYPES update + no
test_invariants narrative update needed. The audit emit's
domain field is 'substation' (not solar's 'solar').

New customer.toml field: [substation_defaults].nerc_cip_default
(optional; one of BCSI / CEII / public / unknown; defaults to
unknown). Wizard surfaces this as the bracketed prompt default
per Q2 of the arc memo.

Tests: ~30-35 in tests/test_wizard_substation.py covering
question→TOML projection (every field; both thermal and
uv_corona/visual_rgb sub-table shapes); stdin-driven E2E with
customer profile fixture with + without [substation_defaults];
NERC CIP validation (all 4 values + invalid rejection);
short_id collision (refuse + suggest); confirm-decline; audit
emit; legacy-fixture path; common-helpers drift-guard (solar
wizard's imports still resolve through _common.py).

Branch: feat/terranova-wizard-substation-bootstrap. Open as
PR #121. ~500-650 LOC + ~30-35 tests.
```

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

## What I'd recommend for the next session

The roadmap is **quiet**. No arc is mid-flight; no small follow-ups
are queued. The recommendation menu below ranks by customer-value /
scope ratio.

Prompt 2 (audit-log dashboard arc) is the most strategically
valuable move — materially upgrades the platform's compliance posture
and #108's `distance_source_counts` payload is exactly the kind of
query a fleet-compliance dashboard would surface. Multi-PR scope;
starts with a memo so the next session can hand off cleanly.

Prompt 1 (site-bootstrap wizard scoping memo) is the right move if
the operator-wizard arc's customer-feedback signal stayed strong
(the new-hire critique that drove the arc was a single conversation —
hold off until at least one more operator session validates the
pattern in the field).

Prompt 3 (thumbnail byte-stability) is the smallest-scope tidy
follow-up — clears the demo-regen noise PR #111's commit body
flagged. ~5 LOC + a regen.

Prompt 4 (SDK-shim PR ε' check-in) is the right move if the
platform-owner has progressed the blackbody rig procurement since
2026-06-05; otherwise it's a no-op session.

**Skip**: SDK-shim PR ε' implementation itself (still blocked on
external rig procurement) and PR δ' (FLIR Atlas — conditional; no
customer driver yet).
