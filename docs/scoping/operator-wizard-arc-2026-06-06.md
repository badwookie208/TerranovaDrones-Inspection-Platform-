# Operator wizard arc — scoping memo

**Status:** ✅ **ARC COMPLETE.** All three PRs shipped (PRs #106 +
#107 + #110). PR α shipped 2026-06-06 (PR #106) + PR α.1 shipped
same-day (PR #107 — KMZ auto-populate of the `[flight]` block +
confirm-before-write, driven by the 2026-06-06 new-hire critique
re-asked mid-session). PR β polish closed the arc at PR #110
(2026-06-07) — `PreflightGateError` fix-path message, operator
walkthrough rewrite, `PRE-FLIGHT-INTAKE-COMPLETED.toml.example`
reference, `python -m tnv.wizard --help` polish. All four
original load-bearing decisions resolved 2026-06-06 via
AskUserQuestion before code; PR α.1's two extra decisions (KMZ
drift posture + confirm-step scope) resolved 2026-06-06
same-day.
**Date:** 2026-06-06 (memo + opening branch)
**Driver:** New-hire usability review at the close of the 2026-06-06
session flagged the **#1 friction point** for junior operators: the
gate-fired-but-no-wizard-to-satisfy-it gap PR #105 introduced. The
pre-flight gate is policy-correct + makes the new-hire experience
materially worse, not better, because the gate fires before any
operator-friendly path exists to satisfy it. This arc closes that
loop without re-litigating the gate itself.

## Honest scope statement — read first

**This is intentionally a small arc — 2 PRs.** The new-hire review
surfaced a broader "TOML editing as UX" problem (site bootstrap,
customer onboarding, post-flight transcription); this arc deliberately
scopes ONLY the pre-flight gate wizard to validate the pattern before
expanding. If operators love it + use it, the next arc covers the
remaining TOML editing surfaces. If they don't, the smaller scope
limits the misfire.

**Out of scope for this arc**: full site bootstrap (replacing
`bin/tnv-new-site.ps1`), customer onboarding wizard, Qt operator panel
integration, post-flight transcription. Each is a separate future arc
on its own merits.

## Investigation findings (2026-06-06)

### Current operator surfaces

| Surface | Path | Role |
|---|---|---|
| Paper PRE-FLIGHT-INTAKE form | `customers/_template/PRE-FLIGHT-INTAKE.md` | Field-side discipline + IEC gating checklist. Filled by hand on site. |
| Pre-flight gate (PR #105) | `tnv.preflight` | Blocks `tnv.analyze` until `[pre_flight_gate].checklist_completed = true` is in `site.toml`. Bypass for legacy fixtures. |
| Pre-flight TOML target | `site.toml [pre_flight_gate]` block | What the wizard writes. Also `[flight]` + `[acquisition]` for the IEC gating values the same paper form captures. |
| DJI Pilot 2 KMZ ingest (PR #105) | `tnv.preflight.parse_dji_pilot2_mission` | Optional KMZ comparison; flags transcription drift on altitude + gimbal-pitch. |
| Existing CLI surface | `python -m tnv.<module>` | Every other operator-facing tool — analyze, report, delivery — runs as a `python -m tnv.X` CLI. |

### The new-hire gap

PR #105 raises `PreflightGateError` with a message that tells the
operator *what's missing* but not *how to fix it*. A junior operator
who hasn't read the codebase doesn't know:

1. That `[pre_flight_gate]` is a TOML block (vs a separate file / DB
   row / env var).
2. What fields it needs (`checklist_completed` + `confirmed_by` +
   `confirmed_at_utc`).
3. What format `confirmed_at_utc` accepts (ISO 8601 with `Z` /
   `+00:00` / tz-naive — all three TOML-valid but only the first two
   read clean in audit-log queries).
4. That the `[flight]` / `[acquisition]` blocks the paper form also
   captures need to be transcribed in the same edit.

The wizard closes all four of these in one interactive session.

## Load-bearing decisions — resolved 2026-06-06 via AskUserQuestion

1. **Wizard surface**: **CLI** (`python -m tnv.wizard preflight
   <site_dir>`). Reuses the established CLI surface; ships as a single
   new module; stdlib-only path possible. Qt operator panel deferred
   — the Qt screens churned a lot in the adaptive-assistant arc
   (#94-98) and the right wrapping shape isn't obvious yet.
2. **Arc scope**: **Pre-flight gate wizard only** (~2 PRs). Defer
   full site-bootstrap + customer-onboarding wizards until this one
   ships + we see how operators actually use it. Validates the
   wizard pattern with the lowest-risk scope.
3. **Dependency posture**: **Stdlib-only**. `input()` + ANSI escape
   codes; no `questionary` / `rich` / `prompt_toolkit`. Matches the
   platform's established posture (every new module from the
   2026-06-06 session was stdlib-only). Limited prompt UX is
   acceptable for v1; can swap to a richer library later if operator
   feedback demands it.
4. **PR α scope**: **Pre-flight wizard (read + write the gate
   block)**. `python -m tnv.wizard preflight <site_dir>` walks the
   operator through the paper-form questions, reads existing
   `[pre_flight_gate]` if present, writes a complete block + optional
   `dji_pilot2_mission` path + the `[acquisition]` values needed for
   IEC gating. ~300-400 LOC + tests.

## Proposed phased plan (2 PRs)

### PR α — Pre-flight gate wizard (CLI, stdlib-only) ✅ SHIPPED (PR #106, 2026-06-06)

~300-400 LOC + tests. **The wedge.**

- New `tnv/wizard/__init__.py` + `tnv/wizard/preflight.py` (~300
  LOC). The package convention reserves room for future arc growth
  (`tnv/wizard/site.py`, `tnv/wizard/customer.py`) without
  restructuring later.
- New `tnv/wizard/cli.py` — argparse dispatcher. `python -m
  tnv.wizard preflight <site_dir>` is the v1 subcommand; adding
  more subcommands later is purely additive.
- Interactive prompt loop walks the operator through ~12 questions
  mapping directly to the paper PRE-FLIGHT-INTAKE form sections A,
  B, C, D:
  - A.1 confirmed_by (pilot name)
  - A.2 DJI Pilot 2 KMZ path (optional)
  - A.4 emissivity, reflected_apparent_temperature_c
  - B irradiance_w_per_m2, wind_avg_m_per_s, wind_gust_m_per_s,
    sun_elevation_deg (gate values per IEC TS 62446-3 §6.2 — fail the
    wizard if any required threshold isn't met)
  - C post-flight notes (free-form, optional)
  - D confirmed_at_utc (default = now)
- Pure functions for the question → TOML projection so unit tests
  cover the value mapping without a stdin-driven E2E.
- Reads existing `site.toml`, parses the existing block (if any),
  preserves unrelated blocks (`[flight]`, `[customer]`, `[site]`,
  etc.) by re-serializing with `tomli_w`.
- Writes back: opens `site.toml` with a single write to avoid
  partial-write corruption on Ctrl-C.
- Validation: IEC threshold check on irradiance / wind values
  surfaces as a "STOP: do not fly" message (matching the paper
  form's "STOP IF NO" markers); operator can override with explicit
  `--allow-noncompliant` flag + a forced bypass_reason.
- KMZ comparison: if path is supplied, parse via
  `tnv.preflight.parse_dji_pilot2_mission` + display side-by-side
  with the operator's typed values; flag mismatches inline.
- Emits a new audit event `operator.wizard_completed` (event #37)
  on successful completion. Carries: wizard_kind (`"preflight"`),
  fields_written list, kmz_ingested bool, noncompliant_override
  bool. Same KNOWN_EVENT_TYPES + test_invariants narrative + drift-
  guard discipline as all prior new events.
- ~15-20 tests in `tests/test_wizard_preflight.py`: unit tests for
  the question → TOML projection + IEC threshold gating; stdin-
  driven E2E with `io.StringIO`-fed input + tmp_path-rooted site
  fixture; "preserves existing unrelated TOML blocks" regression
  test; audit-event emit verification.
- Updates `customers/_template/PRE-FLIGHT-INTAKE.md` section D to
  document the wizard as the canonical transcription path (paper
  form → wizard prompts → site.toml).

### PR α.1 — KMZ → `[flight]` auto-populate + confirm-before-write ✅ SHIPPED (PR #107, 2026-06-06)

Unplanned follow-up to PR α driven by the same-day new-hire critique
re-ask. Closed the top two friction points the critique surfaced:

- **KMZ → `[flight]` auto-populate**. When the operator supplies a
  parseable DJI Pilot 2 KMZ, the wizard asks "Use KMZ values as
  defaults for the [flight] block?" + walks the operator through
  seven per-field prompts (altitude AGL, gimbal pitch, photo
  interval, flight speed, course angle, side/front overlap) with
  the KMZ value as the bracketed default. Closes the "wizard knows
  12 of 25 fields" gap by ~7 more fields with zero new input UX
  primitives — extends the existing default-in-brackets convention.
- **Confirm-before-write step**. After the question loop + IEC §6.2
  check, displays the projected field list + IEC status + KMZ
  provenance + asks "Write to site.toml? [Y/n]". `n` aborts
  cleanly (no TOML written, no audit event emitted).

Two PR α.1 decisions resolved via AskUserQuestion before code:

1. **Drift posture**: KMZ proposes as default; operator types to
   override (matches the existing question UX). Other options
   considered: KMZ wins silently; operator-typed wins (informational
   KMZ-only display).
2. **Confirm scope**: always (every wizard run). Other options:
   only on noncompliant override; never (defer).

Audit-event extension: `operator.wizard_completed` (event #37)
gains two new detail fields without registering a new event type:

- `kmz_parsed` (bool) — distinguishes "supplied + parsed" from
  "supplied but missing on disk" (the existing `kmz_ingested`
  field).
- `flight_fields_from_kmz` (list) — per-field provenance for the
  `[flight]` values; operator-typed overrides drop from this list
  even when the typed value equals the KMZ value.

New `WizardResult.aborted_reason` field distinguishes the two
not-written paths: `"iec_stop"` vs `"confirm_declined"`.

5 new tests; full suite 1873 passed. No drift-guard update
required (no new event type).

### PR β — Wizard discoverability + new-hire ergonomics ✅ SHIPPED (PR #110, 2026-06-07)

~150 LOC + tests + docs as scoped; closed the arc the next session
after PR α + α.1. No PR-β-specific open scope questions (the memo
flagged "mechanical polish; no open decisions"). Clean first-try
CI green on every shard.

- Updated `tnv.preflight.PreflightGateError`'s message to include
  the wizard suggestion: "no pre-flight checklist on file. Run
  `python -m tnv.wizard preflight <site_dir>` to fill it in
  interactively, or transcribe the paper PRE-FLIGHT-INTAKE form
  by hand." Closed the "gate fires + no fix path" friction
  explicitly.
- `docs/operator/how-to-run.md` updated with the wizard as the
  primary path; the manual TOML edit demoted to "advanced"
  section.
- New `customers/_template/PRE-FLIGHT-INTAKE-COMPLETED.toml.example`
  showing a fully-filled `[pre_flight_gate]` block for operators
  who prefer copy-paste over the wizard.
- `python -m tnv.wizard --help` polish surfacing every subcommand
  — future-proofed for the `site` / `substation` / `customer`
  subcommands the later arcs (#118 / #121 / #124) added without
  restructuring.

## Open scope questions — decide before each PR lands

For PR α:

1. **TOML write strategy**: `tomli_w` (project already uses it in
   tests) vs roundtrip via `tomlkit` (preserves comments + ordering
   but adds a dep). Recommend `tomli_w` — comments in `site.toml`
   are minimal today and adding `tomlkit` violates the stdlib-only
   posture this arc committed to.
2. **IEC threshold override UX**: prompt-driven (`--allow-
   noncompliant` flag → wizard asks for `bypass_reason`) vs
   require-flag-and-reason (`--allow-noncompliant "winter capacity
   check, irradiance fail expected"`). Recommend the latter —
   forces the reason into the command history + audit log without a
   separate prompt.
3. **Mid-wizard Ctrl-C posture**: discard all input vs save partial
   progress with `checklist_completed = false`. Recommend discard —
   partial progress invites the "did the wizard actually finish?"
   class of bugs; the user can re-run.

For PR β: no open decisions; mechanical polish.

## Recommended starting move

**Start PR α immediately.** All four load-bearing decisions are
resolved + the scope is well-bounded. PR α's three open scope
questions are all "lean toward the recommendation" tier — surface
them via AskUserQuestion at the top of the implementation session if
you want them locked, but PR α can ship without re-asking if the
implementer follows the recommendations.

**Concrete shape for PR α**:

- Branch: `feat/terranova-preflight-wizard` (or split — see next
  paragraph).
- File layout: `tnv/wizard/__init__.py` (package marker) +
  `tnv/wizard/cli.py` (dispatcher) + `tnv/wizard/preflight.py`
  (the preflight subcommand implementation).
- Audit event #37: `operator.wizard_completed` — register in
  `tnv.audit_log.KNOWN_EVENT_TYPES`, document in
  `tests/test_invariants.py` narrative, update the `expected`
  frozenset drift-guard.
- Tests: 15-20 in `tests/test_wizard_preflight.py`.
- Docs: `customers/_template/PRE-FLIGHT-INTAKE.md` section D
  update.
- PR body: reference this memo + the new-hire critique as the
  driver; call out that PR β is the polish follow-up that updates
  the `PreflightGateError` message + `docs/operator/how-to-run.md`.

**Should PR α and the memo ship together or separately?** Both
options work. **Recommend together** as a single branch + PR — the
memo is small enough (~200 LOC) to bundle with PR α's ~400 LOC, and
shipping them together means the memo's resolved decisions are
visible to a reviewer reading PR α. If the implementer prefers a
clean "memo lands first" cadence, split into two PRs is fine — the
memo is forward-compatible with either choice.

## Total estimated effort

2 PRs × 1 session each = **~2 focused sessions**. PR α is the larger
of the two (~400 LOC + 15-20 tests + memo bundling); PR β is
mechanical (~150 LOC + the new template file + the docs update).

## Related work / references

- **PR #105** — pre-flight gate + DJI Pilot 2 KMZ ingest. This arc
  exists because #105 introduced a gate without an operator-friendly
  satisfaction path. See `docs/handoff-prompts-2026-06-06.md` for
  the broader new-hire critique that surfaced the gap.
- **`customers/_template/PRE-FLIGHT-INTAKE.md`** — the paper form
  the wizard mirrors. Section + question structure carries over 1:1.
- **`tnv/preflight.py`** — the gate + KMZ parser the wizard
  consumes. `tnv.preflight.read_preflight_checklist` /
  `tnv.preflight.parse_dji_pilot2_mission` are the read-side
  primitives.
- **`tnv/audit_log.py:KNOWN_EVENT_TYPES`** — registration site for
  the new `operator.wizard_completed` event.
- **`tests/test_invariants.py`** — narrative + drift-guard the new
  event must update (same discipline as every prior new event from
  the 2026-06-05 + 2026-06-06 sessions).
- **2026-06-06 new-hire usability critique** — the conversational
  artifact that drove this arc; not stored as a separate doc, but
  the platform owner's session summary captures the core findings.
