# G7 — Aircraft calibration profile arc — scoping memo

**Status:** SCOPING LOCKED. Four load-bearing decisions resolved via
AskUserQuestion 2026-06-27 (all recommended-pick). No code shipped yet.
PR α next.
**Date:** 2026-06-27
**Driver:** Last open item from the 2026-06-24 solar+substation feature
stocktake ([`solar-substation-feature-stocktake-2026-06-24.md`](solar-substation-feature-stocktake-2026-06-24.md), G7 line
222). Closes the operator quality-of-life gap where the seven
calibration fields the camera-calibration arc (#82-#85) wired through
the pipeline must be re-typed for every flight in the Acquisition panel
or `tnv wizard preflight`, even though most of those values are
**device-physical** (per aircraft) and stable across weeks-to-months.
Today's situation: operator with three M3T's, one H30T, and an XT2
re-types the same emissivity / `sensor_calibration_id` /
`calibration_date_utc` / `nuc_last_done_utc` / `distance_to_target_m`
per aircraft per flight. NUC and factory calibration dates have no
per-aircraft traceability over time.

## Honest scope statement — read first

**Small operator-side arc, 3 PRs / ~1 week.** Stocktake estimated "1 PR,
operator-GUI only, ~1 week" — split into three per
[[feedback-small-bite-prs]] so each PR lands ~300-450 LOC of
independently-shippable customer value: (α) data layer + power-user
CLI, (β) GUI screen + nav-rail entry, (γ) acquisition-panel autofill.
Each PR is independently revertable if a single piece needs to back
out without losing the others.

**No SaaS-backend changes.** This is operator-org-internal config; the
SaaS backend has no concept of "the operator's drone fleet" and
shouldn't. Aircraft profiles never leave the operator workstation
unless an audit-log query specifically asks for them.

**No new dependencies.** Pure stdlib + existing PySide6 + existing
`tnv.audit_log` / `tnv.wizard._common` patterns. No `dronekit`, no
device discovery, no MAVLink. The profiles are operator-curated
records, not auto-discovered from the airframe.

## Strategic alignment (vs [`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md))

| Priority | How G7 honors it |
|---|---|
| 1. Solar + substation focus | Both verticals benefit; M3T / H30T / M30T are flown across both. Methane / agriculture explicitly out (their thermal payloads would need a separate per-airframe profile that's not being shipped now). |
| 2. Fresh-hire operator UX | First-class **Aircraft** nav-rail entry; CRUD via GUI; no env vars; no `python -m tnv` references in operator path. CLI exists as power-user secondary path per [[reference-terranova-platform]] convention. |
| 3. Robust backend (permanent priority) | N/A — operator-side feature. SaaS backend untouched. |

**Anti-priorities checked**: no methane / ag surface; no CLI-only operator
path; no env-var burden; no deferred architectural invariants.

## Investigation findings (2026-06-27)

### What's already in place (camera-calibration arc #82-#85, 2026-06-05)

| Surface | File | What exists |
|---|---|---|
| Calibration field capture | `tnv/wizard/preflight.py:WizardAnswers` + `terranova_operator/screens/intake_panels/acquisition.py` | Seven fields: `emissivity`, `reflected_temp_c`, `rh_percent`, `pressure_hpa`, `sensor_calibration_id`, `calibration_date_utc`, `nuc_last_done_utc`, `distance_to_target_m`. Round-trip through draft TOML + promote to `site.toml [acquisition]`. |
| Provenance chain | `tnv/detect.py::_build_calibration` + `_resolve_calibration_sources` | Per-field precedence: `[acquisition]` → `[detect]` legacy → IEC default / hard fallback. Source map per field. |
| Audit events | `tnv/audit_log.py::KNOWN_EVENT_TYPES` | `calibration.source_resolved` (info, always), `calibration.iec_validity_warning` (warning, conditional), `calibration.atmospheric_transmittance_resolved` (info, always). |
| Field-tablet calibration form | `terranova_operator/field_tablet/server.py` + `index.html` | Seven-field card under "Acquisition conditions". |
| AcquisitionPanel "Calibration (camera + atmosphere)" card | `terranova_operator/screens/intake_panels/acquisition.py` | Range-clamped emissivity spin box `[0.80, 0.95]`; stale-cal-date (>2y) non-blocking warning label. |
| AI narrator of calibration warnings | `terranova_operator/services/calibration_narrator.py` | Reads `calibration.iec_validity_warning` + `calibration.source_resolved` audit events; assembles `AskRequest` for the AIAssistantPanel. |
| NUC EXIF reader | `tnv/exif_nuc.py` | Best-effort DJI thermal `LastNUC` tag read; "spike status" (no vendor-certified tag contract); per-flight EXIF wins over `[acquisition]` for NUC date. |

### What's NOT in place (the gap)

- **No per-aircraft data store.** No `aircraft_profiles.toml`, no
  `Aircraft` dataclass, no `tnv.aircraft_profiles` module. The closest
  thing today is the paper-form `Aircraft serial: ___ (M3T / M400+H30T)`
  field in `customers/_template/PRE-FLIGHT-INTAKE.md` — captured by
  pilots but not consumed by any code.
- **No "pick aircraft" UX at inspection-creation time.** Operator
  re-types all seven calibration fields per flight per aircraft.
- **No NUC history per aircraft.** `nuc_last_done_utc` lives in
  `[acquisition]` per-flight, never aggregated. A pilot can't answer
  "when did M3T s/n 12345 last get a NUC?" without grepping every
  site.toml across `sites/`.
- **No calibration-date history per aircraft.** Same shape as NUC.
- **No way to mark an aircraft as decommissioned / out-of-service.**
  Today a sold or grounded drone leaves no record beyond its last
  appearance in old `site.toml` files.
- **Provenance chain has no aircraft layer.** `_build_calibration`
  walks `[acquisition]` → `[detect]` → IEC default. A new
  `aircraft_profile` layer needs to slot between `[acquisition]` and
  `[detect]` so a hand-edited per-flight value still wins over the
  profile's default (operator-typed-this-flight beats device-default).

## Load-bearing decisions (LOCKED 2026-06-27 via AskUserQuestion)

### D1 — Storage scope = global fleet config
**Decision:** Single repo-level file at `config/aircraft_profiles.toml`.
**Rejected alternatives:**
- Per-customer (`customers/<slug>/aircraft_profiles.toml`): physical
  aircraft don't belong to customers; M3T s/n 12345 has the same
  factory calibration regardless of which solar farm it flies over.
  Duplication.
- Hybrid (global pool + per-customer overrides): premature; if a
  customer needs site-specific emissivity overrides, they can hand-edit
  `[acquisition]` per flight (which today already wins over any
  default via D5 below).

**Why:** matches operator mental model ("my drones"). Same precedent
as `config/iec_thresholds.toml` (repo-level operator-org config) vs
`customers/<slug>/customer.toml` (per-customer config).

### D2 — GUI placement = new top-level Aircraft nav-rail entry
**Decision:** Add `NavEntry("aircraft", "Aircraft")` to
`terranova_operator/navigation.py::NAV_ENTRIES` between Customers and
Sites && Inspections (operator-org-owned resources grouped at top of
nav; inspection-flow entries below).

**Rejected alternatives:**
- Tab inside Settings/preferences: lower discoverability; fresh-hire
  model expects first-class noun parallel to Customers.
- Inline panel in Acquisition screen only: couples aircraft management
  to inspection-creation; operator can't update a NUC date without
  starting a new inspection draft.

**Why:** strategic-direction priority 2 favors visible nav for
discoverability. Reuses `screens/customers.py` + `customer_form.py`
template (list / filter / form-dialog pattern) for one-arc
architectural reuse.

### D3 — Profile granularity = per-serial
**Decision:** Primary key = aircraft serial number (string). Model is
a field on the profile, not the key.
**Rejected alternative:** Per-model only (M3T's share one profile,
H30T's share one): loses NUC + factory-cal-date traceability, which
are per-physical-device facts. Defeats the point of the arc.

**Why:** NUC date and `sensor_calibration_id` and `calibration_date_utc`
are device-physical. An operator with two M3T's has two distinct NUC
histories.

### D4 — PR shape = 3-PR split (α data+CLI, β GUI, γ acquisition autofill)
**Decision:** Three small PRs per [[feedback-small-bite-prs]] sweet
spot. Each is independently shippable customer value:
- α: power-user CLI works against config file; no GUI yet
- β: GUI works end-to-end for CRUD; no acquisition autofill yet
- γ: acquisition picker + autofill closes the loop

**Rejected alternative:** Single bundled PR (~1500 LOC): exceeds
small-PR sweet spot; review surface higher; revert blast radius wider.

**Why:** matches the camera-calibration arc shape (4 PRs each
independently mergeable) and the wizard arcs (3-4 PRs each).

## Open questions (to resolve mid-arc, NOT load-bearing for memo)

### Q1 — Display name vs serial as user-facing identifier?
**Recommendation (defer to PR β UX call):** show both. Picker rows:
`M3T "Charlie" (s/n 12345)`. Primary key in TOML is still serial; the
display name is an optional convenience field. Operators with a small
fleet name their drones; operators with a large fleet often don't.

### Q2 — Stale-flag thresholds for NUC + factory cal?
**Recommendation (defer to PR β):**
- Factory cal: > 2 years → non-blocking yellow warning (matches PR α
  of camera-cal arc precedent).
- NUC: > 7 days → yellow warning; > 30 days → red warning. The
  M3T/H30T uplift-stage NUC has minutes-to-hours stability; > 7 days
  is "you probably forgot to NUC before this flight."

To be confirmed by owner at PR β review; thresholds carry compliance
implications and aren't a polish call.

### Q3 — Does the profile carry per-site atmospheric defaults (rh_percent, pressure_hpa)?
**Recommendation (defer to PR α):** NO. Those values are
**site-meteorological**, not device-physical. Profile carries only:
`emissivity` (sensor-cal-derived), `sensor_calibration_id` (factory),
`calibration_date_utc` (factory), `nuc_last_done_utc` (device-physical
last-NUC), `distance_to_target_m` (flight-geometry default for this
aircraft's typical mission). Atmospheric fields stay per-flight in
`[acquisition]`.

### Q4 — Backwards compatibility for sites already onboarded?
**Recommendation (resolved in PR α via the provenance chain):** ZERO
operator action required. `_build_calibration` extended to walk
`[acquisition]` → `aircraft_profile` (NEW) → `[detect]` → IEC
default. Sites with no aircraft picked at intake fall through exactly
as today. Drift-guard test pins this.

### Q5 — Aircraft picker UX in AcquisitionPanel (PR γ): required / optional / default-to-last-used?
**Recommendation (defer to PR γ):** optional with default = last-used
aircraft (per-operator `~/.tnv/last_aircraft.toml` cache). Required
would block operators who haven't entered profiles yet (breaks the
"sites without profiles still work" PR α invariant). Pure-optional
defeats the autofill-by-default UX goal. Last-used is the standard
GUI default for "you almost always pick the same thing again."

### Q6 — Provenance chain ordering — does aircraft_profile beat or lose to acquisition?
**Recommendation (resolved in PR α):** `[acquisition]` BEATS
`aircraft_profile`. Rationale: per-flight hand-typed value is the
strongest signal of operator intent for this specific flight (might
be a known anomaly on this aircraft today, might be a one-off cal
check). The profile is a default that the autofill writes into
`[acquisition]` at intake time — once written, it lives there as a
hand-edit-equivalent and the provenance source-map records
`acquisition` (correct: the operator confirmed it at intake). PR γ's
autofill copies profile values into `[acquisition]` rather than
storing a `(aircraft_serial)` reference, so the chain is conceptually
simple: profile values feed intake, intake feeds the chain.

(This means the provenance-chain layer is **actually unchanged** —
the source map continues to report `acquisition` for autofilled
values, with a new audit event `acquisition.aircraft_profile_applied`
emitted at autofill time so the audit trail shows where the values
originated. Saves one tier in the precedence chain + keeps the
existing four `calibration.source_resolved` source values unchanged.)

## Proposed phased plan (3 PRs)

### PR α — Data layer + power-user CLI

**Scope (~300-400 LOC).** Lands the config file + read/write helpers +
a `tnv wizard aircraft` subcommand for power-users. No GUI changes.

- **`config/aircraft_profiles.toml`** new file, repo-level. Schema:
  ```toml
  [[aircraft]]
  serial = "1ZNCK7T0014567"      # primary key; required
  model = "M3T"                   # required; M3T / M30T / M400+H30T / XT2 / H20T / other
  display_name = "Charlie"        # optional; for GUI/CLI labels
  emissivity = 0.88               # device-default (per sensor cal)
  sensor_calibration_id = "DJI-FACTORY-2024Q3-1245"  # factory cal ID
  calibration_date_utc = "2024-07-15"
  nuc_last_done_utc = "2026-06-21T18:30:00Z"
  distance_to_target_m = 40.0     # typical mission default
  notes = "Returned from DJI service center 2024-Q3; spare battery flagged."
  decommissioned_at_utc = ""      # ISO date when sold/grounded; empty = active
  ```
  Comment header explains each field + cross-refs the
  `[acquisition]` precedence chain.
- **`tnv/aircraft_profiles.py`** new module. Pure-Python, never raises
  on read (best-effort; missing / malformed file → empty list).
  Public surface:
  - `@dataclass(frozen=True) AircraftProfile`
  - `load_profiles(repo_root: Path) -> list[AircraftProfile]`
  - `save_profiles(profiles: list[AircraftProfile], repo_root: Path)`
    — atomic write via temp file + rename
  - `get_profile_by_serial(serial: str, repo_root: Path) -> AircraftProfile | None`
  - `active_profiles(profiles) -> list[AircraftProfile]` filters out
    decommissioned
- **`tnv.wizard.aircraft`** new subcommand following `wizard.customer`
  / `wizard.site` / `wizard.substation` template:
  - Bare-call → picker (list / add / edit / decommission / show /
    quit), same shape as `wizard/cli.py::_PICKER_TABLE`
  - `tnv wizard aircraft add` interactive prompts for all fields
  - `tnv wizard aircraft list` plain-text or JSON output
  - `tnv wizard aircraft show <serial>`
  - `tnv wizard aircraft decommission <serial> [--date YYYY-MM-DD]`
  - Re-prompt-on-invalid loops for serial uniqueness, model
    validation, ISO-8601 dates (matching the wizard's existing
    discipline)
- **Audit events** new in `KNOWN_EVENT_TYPES`:
  - `aircraft_profile.created` (info)
  - `aircraft_profile.updated` (info; carries which fields changed)
  - `aircraft_profile.decommissioned` (info)
  Narrative entries added to `test_invariants.py` per the established
  convention.
- **Picker registration**: `tnv/_top_launcher.py::_TOP_TABLE` +
  `_DELEGATIONS` gain an `aircraft` entry under Setup category (same
  category as `customer` / `site` / `substation` wizards).
- **No detect-pipeline changes** — provenance chain stays as today.
  PR γ writes profile values into `[acquisition]` so the chain
  doesn't need a new layer.
- **Drift-guards**:
  - `tests/test_aircraft_profiles.py`: load/save round-trip, malformed
    file fallback, serial uniqueness, decommission-then-list
  - `tests/test_aircraft_wizard_cli.py`: subcommand dispatch, bare-call
    picker, re-prompt-on-invalid loops
  - `tests/test_cli_prog.py`: extended with `aircraft` subcommand
  - `tests/test_top_launcher.py`: aircraft entry in `_TOP_TABLE`
  - `tests/test_daily_workflow_docs.py`: walkthrough mentions
    `aircraft` subcommand
  - `tests/test_invariants.py`: three new event types in narrative

**Estimated suite delta:** +18 to +24 tests.

### PR β — GUI Aircraft screen + nav-rail entry

**Scope (~400 LOC).** Lands the Qt screen + form dialog + nav-rail
entry. No acquisition-panel changes (γ does that).

- **`terranova_operator/screens/aircraft.py`** new `AircraftScreen`
  modeled on `screens/customers.py`:
  - Table view: Serial | Model | Display name | NUC date (with
    stale indicator) | Cal date (with stale indicator) | Status
  - Filter QLineEdit by serial / display_name / model
  - "New aircraft…" button → opens `AircraftForm` dialog
  - Double-click row → opens `AircraftForm` for edit
  - "Decommission" action (context menu + dedicated button) with
    confirm dialog
  - Empty state: "No aircraft profiles yet — click 'New aircraft…' to
    add your first drone." (matches the
    `(no saved queries — …)` pattern from #157)
  - Status bar text: "N active, M decommissioned" — no filesystem
    path leakage (per #177 newcomer-polish rule)
- **`terranova_operator/screens/aircraft_form.py`** new
  `AircraftForm` (QDialog) modeled on `screens/customer_form.py`:
  - Single tab (no need for multi-tab; few fields)
  - Field rows: Serial (required, unique), Model
    (QComboBox: M3T / M30T / M400+H30T / XT2 / H20T / Other),
    Display name (optional), Emissivity (QDoubleSpinBox clamped
    `[0.80, 0.95]` mirroring AcquisitionPanel), Sensor calibration
    ID, Calibration date UTC (QDateTimeEdit), NUC last done UTC,
    Typical distance to target (m), Notes (QTextEdit)
  - `ValidationHintWidget` instances for: stale cal date (> 2 years
    per Q2), stale NUC (> 7 days yellow, > 30 days red, thresholds
    pending owner confirmation at review)
  - "Save" gated on valid serial + model
- **`terranova_operator/services/aircraft.py`** thin wrapper service
  mediating between screen and `tnv.aircraft_profiles` (per the
  established `services/<feature>.py` pattern from the GUI parity
  arc — screens never import `tnv.*` CLI primitives directly because
  CLI exits on bad input would kill the operator app)
- **`terranova_operator/navigation.py`** add
  `NavEntry("aircraft", "Aircraft")` between Customers and
  Sites && Inspections
- **`terranova_operator/main_window.py`** mount `AircraftScreen` into
  the QStackedWidget
- **Drift-guards**:
  - `tests/operator/test_aircraft_screen.py`: list render, filter,
    new-aircraft dialog opens, edit dialog opens with prefilled
    values, decommission flow, empty-state copy, status-bar absence
    of filesystem path
  - `tests/operator/test_aircraft_form.py`: field round-trip, serial
    uniqueness validation, model combo populated, stale-date hints
    fire at correct thresholds, save disabled until valid
  - `tests/operator/test_main_window_smoke.py`: extended to include
    aircraft screen in the QStackedWidget walk
  - `tests/operator/test_navigation.py`: NAV_ENTRIES has 6 entries
    in the new order

**Estimated suite delta:** +14 to +18 tests.

### PR γ — Acquisition-panel autofill + audit event

**Scope (~250-350 LOC).** Closes the loop: at intake time, picking an
aircraft pre-fills the calibration fields. Lands the
`acquisition.aircraft_profile_applied` audit event.

- **`terranova_operator/screens/intake_panels/acquisition.py`** gains
  a new aircraft picker row at the top of the "Calibration (camera +
  atmosphere)" card:
  - QComboBox listing active profiles as `<display_name> (s/n
    <serial>) — <model>`; "(none — hand-edit fields below)" as the
    first row (selectable, default for backwards-compat per Q4)
  - Default selection: last-used aircraft from per-operator
    `~/.tnv/last_aircraft.toml` cache, falls back to none
  - Selecting an aircraft populates: emissivity,
    sensor_calibration_id, calibration_date_utc, nuc_last_done_utc,
    distance_to_target_m
  - Atmospheric fields (rh_percent, pressure_hpa, reflected_temp_c)
    stay hand-edited per Q3
  - Selecting "(none)" clears those five fields (operator who
    explicitly picks "none" wants to re-type)
- **Audit event** `acquisition.aircraft_profile_applied` (info) new in
  `KNOWN_EVENT_TYPES`. Fires once per autofill; carries `serial`,
  `model`, `display_name`, `applied_fields` (list of field names).
  Narrative entry added.
- **Last-used cache** at `~/.tnv/last_aircraft.toml`:
  ```toml
  serial = "1ZNCK7T0014567"
  last_used_utc = "2026-06-27T14:32:00Z"
  ```
  Best-effort read/write; missing or malformed file → fall back to
  none. Standard XDG-style path; created on first write.
- **Wizard CLI parity**: `tnv wizard preflight` also offers the
  aircraft picker (between operator intake and calibration block). PS1
  legacy path stays as-is — no need to touch deprecated surface.
- **Drift-guards**:
  - `tests/operator/test_acquisition_panel.py`: picker populated with
    active profiles only (decommissioned filtered), selecting
    populates fields, selecting "(none)" clears, last-used cache
    round-trips, missing/malformed cache falls back to none
  - `tests/test_preflight_wizard.py`: aircraft picker integration
  - `tests/test_invariants.py`: `acquisition.aircraft_profile_applied`
    narrative entry
  - `tests/test_audit_log.py`: emit-path coverage

**Estimated suite delta:** +12 to +16 tests.

## Arc total budget

| | LOC | Tests | Files |
|---|---|---|---|
| PR α (data + CLI) | ~350 | +18-24 | ~8 |
| PR β (GUI screen) | ~400 | +14-18 | ~7 |
| PR γ (acquisition autofill) | ~300 | +12-16 | ~5 |
| **Arc total** | **~1050** | **+44-58** | **~20** |

Each PR fits the [[feedback-small-bite-prs]] sweet spot. Arc as a
whole stays well under 1500 LOC.

## Risk register

- **Risk:** Operators with no aircraft profiles defined hit the new
  picker and don't know what to do.
  **Mitigation:** picker defaults to "(none — hand-edit fields below)"
  so the panel behaves exactly as today until a profile is added. PR α
  ships the data layer; PR β ships the management UI; PR γ ships the
  autofill — so by the time γ lands, β has shipped the path to
  define profiles.

- **Risk:** Serial conflict if operator transfers a drone between
  organizations (re-using a serial after decommission).
  **Mitigation:** uniqueness check is on **active** aircraft only.
  Decommissioned profiles remain in the file for audit trail but
  don't block re-adding the same serial as active.

- **Risk:** NUC stale-warning threshold (Q2) becomes a nag if the
  operator's NUC schedule doesn't match the > 7 days yellow.
  **Mitigation:** threshold configurable in `config/aircraft_profiles
  .toml`'s `[settings]` block (deferred to a follow-on if owner asks);
  default 7d / 30d picked from the camera-calibration arc's stale-cal
  precedent.

- **Risk:** PR γ's autofill writes into `[acquisition]` and the user
  doesn't realize values came from a profile — operator audit trail
  loses the "where did these numbers come from" signal.
  **Mitigation:** `acquisition.aircraft_profile_applied` audit event
  fires on every autofill; AcquisitionPanel grows a small "from
  profile <display_name>" label next to autofilled fields (clears on
  manual edit).

- **Risk:** Decommissioning a profile orphans references in old
  `site.toml` files.
  **Mitigation:** profiles aren't referenced by serial in `[acquisition]`
  — they're write-through (values copied at intake). Old site.toml
  files retain the values they were autofilled with. The
  `aircraft_profile_applied` audit event has the serial for forensic
  lookup; the profile itself stays in the file with
  `decommissioned_at_utc` set, never deleted.

## Out of scope

- **Auto-discovery via MAVLink / DJI SDK.** Profiles are
  operator-curated. Auto-discovery requires per-vendor SDK access
  (DJI MSDK is on the blocked-by-procurement list from PR ε' of the
  SDK-shim arc).
- **Per-customer profile overrides.** D1 rejected; revisit only if
  a customer asks for a site-specific emissivity bracket.
- **SaaS-backend sync.** Profiles never leave the operator
  workstation. If customers ever want to see "which drone flew this
  inspection," that's a separate arc that adds a `aircraft_serial`
  column to the SaaS `inspections` table.
- **Per-site cross-aircraft normalization.** If a customer's solar
  farm has a known emissivity that differs from the aircraft default,
  the operator hand-edits `[acquisition].emissivity` per-flight (PR γ
  ensures hand-edits aren't overwritten by autofill).
- **Pre-existing site backfill.** Old sites without
  `aircraft_profile_applied` events stay as-is. No retro-tagging.

## Cross-references

- [`camera-calibration-arc-2026-06-04.md`](camera-calibration-arc-2026-06-04.md)
  — the four-field provenance chain G7 extends. Read first for context
  on `_build_calibration` and the `[acquisition]` schema.
- [`operator-wizard-customer-arc-2026-06-08.md`](operator-wizard-customer-arc-2026-06-08.md)
  — pattern for the `tnv wizard <subcommand>` PR α uses.
- [`operator-gui-parity-arc-2026-06-14.md`](operator-gui-parity-arc-2026-06-14.md)
  — `services/<feature>.py` wrapper pattern + `ValidationHintWidget`
  reuse pattern PR β follows.
- [`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md)
  — three priorities G7 honors. Anti-priorities checked in the table
  above.
- [`solar-substation-feature-stocktake-2026-06-24.md`](solar-substation-feature-stocktake-2026-06-24.md)
  — line 222: G7 source, "1 PR, ~1 week, operator-GUI only."
