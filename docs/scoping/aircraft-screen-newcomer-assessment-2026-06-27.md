# Aircraft screen newcomer assessment — 2026-06-27

**Status:** assessment complete; **3 sev-2 fixes ship in this PR**;
**6 sev-3 items deferred** to a future polish cycle.
**Date:** 2026-06-27
**Driver:** G7 arc just shipped end-to-end across 5 PRs today
(scoping #214 + α #215 + β #216 + γ #217 + δ #218). New surface
area (AircraftScreen + AircraftFormDialog + AcquisitionPanel
picker) has never been newcomer-assessed. First cycle.

**Lens:** drone-experienced + zero-coding-experience operator,
per the stricter post-strategic-direction-memo lens established
at #177. The operator knows drones, thermal payloads, IEC
standards — they DON'T know code, CLI, file paths, or our
specific platform's mental model.

**Tier:** Tier 1 (code-reading). Tier 1 surfaced 3 sev-2 items
worth fixing before escalating; Tier 3 (scripted pytest-qt
probe) deferred to a follow-on cycle if Tier 1's polish leaves
sev-3-only residuals.

## Scope

In-scope surfaces:
- `terranova_operator/screens/aircraft.py` — AircraftScreen
- `terranova_operator/screens/aircraft_form.py` — AircraftFormDialog
- `terranova_operator/services/aircraft.py` — Qt-free wrapper
- `terranova_operator/screens/intake_panels/acquisition.py` —
  PR γ's aircraft picker integration

Out of scope (CLI surfaces; already shipped):
- `tnv/wizard/aircraft.py` — CRUD wizard (no GUI equivalent gap;
  CLI is power-user secondary per priority 2)
- `tnv/wizard/preflight.py` — preflight picker (PR δ; CLI parity
  with the GUI picker)

## Newcomer journey (the cold walk)

1. Operator opens GUI → sees **Aircraft** in the nav rail (new
   entry per PR β)
2. Clicks Aircraft → empty state ("No aircraft profiles defined
   yet — click 'New aircraft…' to add one. Profiles let the
   Acquisition panel autofill calibration fields per aircraft.")
3. Clicks **New aircraft…** → form opens
4. Fills in serial, model, display name; leaves emissivity at
   default; types factory cal ID + date; types last NUC date;
   leaves distance at 0; types notes; clicks **Save**
5. Form closes; row appears in table; status footer reads "1
   active, 0 decommissioned"
6. Operator starts a new inspection → New Inspection nav entry →
   Customer & Site → Acquisition conditions panel
7. New Aircraft profile picker visible at top of Calibration
   card; defaults to last-used aircraft if cached

## Findings

### Sev-2 (real friction — shipped in this PR)

**S2.1 — Aircraft screen doesn't explain its purpose downstream.**

After saving a profile, no cross-reference to "this auto-fills
the Acquisition panel on your next inspection." The empty-state
copy mentions it, but once the table is populated the operator
loses that context.

Repro: add a profile → close the form → look at the populated
screen. No header text explaining what the screen DOES.

Fix shipped: small descriptive label between the "Aircraft"
title and the button row: "Profiles auto-fill calibration
fields in **New Inspection → Acquisition conditions**. Add or
update a profile here; the next inspection picks up the
defaults."

---

**S2.2 — Decommission confirmation dialog leaks `config/aircraft_profiles.toml`.**

Direct violation of strategic-direction priority 2 (no file
paths in operator-facing copy). Caught in #177's polish sweep
across other screens but the brand-new aircraft screen had its
own dialog text that didn't get the same scrub.

Repro: select an active profile → click **Decommission…** →
read the confirmation dialog body. Current text mentions
`config/aircraft_profiles.toml`.

Fix shipped: rewrite the dialog text without naming the file.
"The profile stays as an audit-trail record but is filtered out
of the Acquisition-panel picker. You can still re-add the same
serial as a new active profile (drone-sold-and-replaced case)."

---

**S2.3 — AcquisitionPanel picker shows last-used aircraft on first paint but calibration fields are blank/default.**

`_populate_aircraft_picker()` sets the picker to the cached
last-used aircraft at init time (with signals blocked to avoid
a spurious audit emit). But the calibration fields stay at
their draft defaults — for a fresh draft, that's
emissivity=0.88 + every other field blank. The picker UI
implies "this aircraft is applied" but the fields don't reflect
it. The operator may not realize they need to interact with the
picker to actually apply.

There's also an audit-log gap: if the operator submits the
draft without touching the picker, no
`acquisition.aircraft_profile_applied` event fires even though
the cached aircraft was implicitly the one used.

Repro: have a cached last-used aircraft (any prior pick or
direct CLI rotation) → open a fresh inspection → look at the
picker vs the calibration fields. Picker says "Charlie (s/n
SN1)"; fields say 0.88 + blanks.

Fix shipped: extend `populate_from_draft()` with a
`_apply_first_paint_autofill_if_appropriate()` call that
triggers autofill + emits the event IFF the picker has a real
aircraft selected AND the calibration fields look untouched
(sensor_calibration_id + calibration_date_utc + nuc_last_done_utc
all blank). Conservative heuristic — won't overwrite hand-entered
values on an edit-mode draft. Closes both the UX inconsistency
AND the audit-log gap.

### Sev-3 (deferred to a future polish cycle)

**S3.1 — Emissivity field has no contextual hint in the GUI form.**
"0.88" with no explanation. Drone-experienced operator should
know the IEC PV-glass standard, but a `ValidationHintWidget`
explainer would help the marginal case + reduce 1-question
support burden. Defer.

**S3.2 — "Last NUC" label assumes the acronym is known.**
Could spell it out once: "Last NUC (Non-Uniformity Correction)".
Defer.

**S3.3 — Stale-cal warning uses jargon "quantitative ΔT readings".**
Could rephrase: "before quoting temperature differences in
customer reports". Defer (the current copy isn't wrong, just
denser than necessary).

**S3.4 — NUC warning text could be more accessible.**
"NUC has minutes-to-hours stability" → "the NUC effect only
lasts minutes to hours between flights". Defer (same
not-wrong-just-dense pattern).

**S3.5 — Distance field at 0.0 silently means "no default".**
Fresh operator might think they need to enter a value. A
placeholder hint or sub-text ("0 = no default; you'll enter
per-flight") would clarify. Defer.

**S3.6 — Populated Aircraft screen has no header description.**
Above the table, just the bare "Aircraft" title. The empty
state has copy; the populated state loses it. S2.1's fix
addresses this partially via the new descriptive label; if it
turns out to need more, revisit in a future cycle. Defer.

## What this PR does NOT do

- **Tier 3 probe via pytest-qt.** Tier 1 surfaced enough sev-2
  to warrant a polish bundle first. If the sev-3 residuals
  after this PR are still meaningful, the next cycle escalates
  to Tier 3 (scripted Qt click-walk through the New aircraft →
  Save → AcquisitionPanel picker → autofill flow). The
  established escalation matrix (#147 / #157 / #177) holds.
- **Substation tab consolidation decision.** Still deferred
  from #157 (sev-2 from the prior operator-GUI assessment); not
  in this assessment's scope.

## Pattern reuse

- The **first-paint autofill heuristic** (autofill only when
  fields look untouched) is reusable for any future "cached
  state pre-fills a panel" surface. Conservative heuristic
  preserves operator intent on edit-mode drafts; not destructive.
- The **descriptive header label** pattern (small explainer
  text between section title and action buttons) was used
  inconsistently across operator screens pre-this PR; consider
  retrofitting other screens (Customers, Sites) in a future
  polish cycle if the same "what's this screen for?" question
  recurs.

## Cross-references

- [`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md)
  — priority 2 (fresh-hire operability) drives the lens
- [`g7-aircraft-calibration-profile-arc-2026-06-27.md`](g7-aircraft-calibration-profile-arc-2026-06-27.md)
  — the arc being assessed
- [`operator-gui-newcomer-assessment-2026-06-24.md`](operator-gui-newcomer-assessment-2026-06-24.md)
  — #177's precedent for this lens + assessment shape
