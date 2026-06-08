# Operator-wizard site-bootstrap arc — scoping memo

**Status:** ✅ **ARC COMPLETE.** Both PRs shipped (PRs #118 + #119,
2026-06-07). PR β (#119) closed the arc. All four arc-level + three
per-PR load-bearing decisions resolved 2026-06-07 via AskUserQuestion
before any code (arc-level four below; per-PR resolutions recorded
in each PR's section):
**Q1 PS1 disposition = coexist + deprecate in docs** (`bin/tnv-new-
site.ps1` stays working but is marked deprecated in the script
header + `docs/customer-onboarding-process.md` Phase 4.1; matches the
preflight wizard arc's "wizard primary, manual edit demotes to
advanced" pattern);
**Q2 wizard UX = interactive prompt for v1; `--from <template>`
deferred** (matches the preflight arc's stdlib-only posture; bulk-
site scripting waits for a real customer driver);
**Q3 vertical scope = solar only for v1** (substation has a
different `[detect]` schema + NERC CIP fields + mission-template
defaults; ships in PR β if operator feedback justifies it);
**Q4 `short_id` generation = auto-generated with preview + override**
(wizard derives `<customer-slug>-<site-name-slug>-<flight-date>`
mirroring PS1's behaviour; operator confirms before write; override
accepted for the demo / one-off cases the platform owner has used).
**Date:** 2026-06-07 (memo).
**Driver:** Three converging signals from the late-2026-06-07
session arc-closure cluster:

1. **The operator-wizard arc closed at #110** (preflight wizard + PR
   β polish). PR α / α.1 / β validated the wizard pattern against
   the 2026-06-06 new-hire usability critique; that critique flagged
   site-bootstrap (along with pre-flight transcription) as the
   higher-friction surface where TOML-by-hand was the worst.
2. **The audit-log dashboard arc closed at #116** introduced the
   third audit-log path family + the `audit_dashboard.query_run`
   event. The dashboard's tenant-isolation gate keys on
   `[detect].tenant_id` from each site's `site.toml` — but the
   current `bin/tnv-new-site.ps1` doesn't write a `[detect]` block
   at all. Every fresh site bootstrapped via the PS1 has to be
   hand-edited to add `[detect].tenant_id` before
   `python -m tnv.audit_dashboard` can find it. **This is a real
   correctness gap, not just a UX one.**
3. **YoY trend arc (#89-#93)** introduced `[site].location_id` as
   the stable cross-inspection identity field. PS1 doesn't write it
   either; today the value falls back to a trailing-date-stripped
   derivation from `short_id` per
   `tnv.site_history.derive_location_id_from_short_id`. The wizard
   can ask once + write the canonical value.

## Honest scope statement — read first

**Small-to-medium arc, 2 PRs / ~2 focused sessions.** Comparable
in scope to the preflight wizard arc (#106 + #110 = 2 PRs,
~3 sessions). The site-bootstrap wizard has:

- **A larger question flow** than preflight (~15 questions vs ~12)
  because site.toml carries `[site]` / `[customer]` / `[flight]`
  / `[detect]` / `[loss_model]` / `[pre_flight_gate]` / `[acquisition]`
  blocks today and the PS1 today only fills ~half of those.
- **A simpler IEC gate story** than preflight (no IEC §6.2
  threshold enforcement at bootstrap time — bootstrap fills the
  schema; the values themselves get filled at flight time).
- **A larger documentation surface** because Q1 = coexist means
  three docs need updates: the new wizard page, the PS1's deprecation
  notice, and `docs/customer-onboarding-process.md` Phase 4.1.

The **load-bearing structural choice** is **whether the wizard
writes the `[detect]` block at bootstrap time** or leaves it as a
post-bootstrap operator step. **Yes** — see §"Investigation
findings" below. The current PS1 leaves `[detect]` unwritten, which
broke the audit-dashboard's tenant-isolation gate; this arc fixes
that gap by writing the block at bootstrap with the canonical
tenant slug + a placeholder `mission_id`.

**Out of scope for this arc**: substation site bootstrap; methane /
agriculture verticals (per ADR-0025 stewardship-mode posture);
bulk-site provisioning via `--from <template>` (Q2 deferral); Qt
operator-panel wrapping (separate arc); customer-onboarding wizard
(separate arc; the inverse problem). Each is a future arc on its
own merits — Q3/Q2 decisions explicitly defer them.

## Investigation findings (2026-06-07)

### What `bin/tnv-new-site.ps1` does today

| Stage | Behaviour |
|---|---|
| CLI shape | `bin/tnv-new-site.ps1 -CustomerSlug X -SiteName Y -CapacityMW Z [-CustomerName ad-hoc] [-FlightDate today]` |
| Customer profile lookup | Reads `customers/<slug>/customer.toml` via Python-embedded-in-PS1; cascades technical + economic defaults into `site.toml`. |
| Ad-hoc fallback | `-CustomerName` alone (no `-CustomerSlug`) creates an ad-hoc site without a customer profile. |
| `short_id` derivation | `<CustomerSlug>-<site-name-slug>-<flight-date>` (or `<site-name-slug>-<flight-date>` for ad-hoc). |
| `site.toml` blocks written | `[site]` / `[customer]` / `[flight]` / `[loss_model]` / `[acquisition]` |
| Subdirs created | `raw/flight-photos/`, `terra-project/`, `pix4d-project/`, `analysis/`, `analysis/anomaly-tiles/`, `deliverable/`, `logs/` |
| Templates copied | `PRE-FLIGHT-INTAKE.md` with `{{SITE_NAME}}` / `{{FLIGHT_DATE}}` / `{{CUSTOMER_NAME}}` substitution; README.md with the workflow checklist |
| Cascade reporting | Prints inherited values (module_w_dc / specific_yield / tariff / PR / logo) to stdout for operator review. |

### What `bin/tnv-new-site.ps1` does NOT do (the gaps the wizard fixes)

1. **`[site].location_id`** — required by YoY trend arc (PR #89).
   PS1 doesn't write it; today the value falls back to
   `tnv.site_history.derive_location_id_from_short_id` (trailing-
   date regex). Re-flights of the same physical site work today
   only because the regex happens to land on the right answer; a
   hand-typed `short_id` with a different shape (e.g. the
   `permian-demo-block-a-2026-05-18` pattern) survives by accident
   not by design.
2. **`[detect]` block** — required for `tnv.detect` runs. The
   block carries `source_type` / `tenant_id` / `site_id` /
   `mission_id` / `emissivity` / `sensor_calibration_id` /
   `calibration_date_utc`, plus the `[detect.validated_ortho]` or
   `[detect.rjpeg_frame]` sub-table matching `source_type`. PS1
   leaves this entirely to the operator to hand-edit. **The
   audit-log dashboard arc's tenant-isolation gate now hard-keys
   on this** — every site without `[detect].tenant_id` is
   invisible to fleet-compliance queries.
3. **`[pre_flight_gate]` block** — required by `tnv.analyze`
   (PR #105 gate). The preflight wizard fills this post-flight, but
   bootstrapping the empty block (or seeding the legacy-fixture
   `bypass = true; bypass_reason = ...` pattern for inherited sites)
   would avoid the `PreflightGateError` surprise on first analyze.
4. **Site-specific overrides for inherited customer defaults** —
   PS1 surfaces what was inherited but doesn't ask the operator
   whether any override is needed (e.g. a site with different
   panel technology than the customer's portfolio default).
5. **Mission template path** — `bin/tnv-new-site.ps1` doesn't
   capture which DJI Pilot 2 KMZ the operator will fly. The
   preflight wizard's PR α.1 added KMZ auto-populate but only at
   flight time; bootstrapping the path would carry it through to
   the gate's KMZ comparison.

### Customer profile resolution surface

| Step | Source |
|---|---|
| Customer existence check | PS1: `Test-Path customers/<slug>/customer.toml`. Wizard: same check via Python `Path.is_file()`. |
| Profile schema | `customers/_template/customer.toml` (116 lines, 10 TOML tables). The wizard's cascade reads `[identity]` (legal name), `[branding]` (logo), `[technical_defaults]` (module_w_dc), `[economics_defaults]` (yield / tariff / PR), `[portfolio]` (cadence). |
| Onboarding flow | `docs/customer-onboarding-process.md` Phase 3 covers customer profile creation; Phase 4.1 invokes `bin/tnv-new-site.ps1`. Updating Phase 4.1 to recommend the wizard is the docs-side closure for this arc. |
| Ad-hoc / prospect sites | PS1's `-CustomerName` alone path. The wizard should preserve this for demo / prospect scaffolds — closing the "I haven't onboarded the customer yet but need a demo site" path. |

### Full `site.toml` field inventory (from `sites/acme-energy-bighorn-2-2026-05-15/site.toml`)

| Block | Fields | Source |
|---|---|---|
| `[site]` | `name` / `short_id` / `location_id` / `capacity_mw` / `location` / `crs_local` | Wizard asks; `short_id` + `location_id` auto-derived per Q4. |
| `[customer]` | `slug` / `name` / `logo_path` | Wizard asks; inherits from customer profile when slug supplied. |
| `[flight]` | `date` / `pilot` / `pilot_credential` / `aircraft` / `altitude_m_agl` / `thermal_gsd_cm` / `overlap` / `photogrammetry` | PS1 hardcodes most; wizard asks (with sensible per-aircraft defaults). |
| `[detect]` | `source_type` / `tenant_id` / `site_id` / `mission_id` / `emissivity` / `ambient_override` / `sensor_calibration_id` / `calibration_date_utc` | **NEW in this arc** — closes the audit-dashboard gap. |
| `[detect.validated_ortho]` | `ortho_path` | NEW. Asked only when `source_type=validated_ortho`. |
| `[detect.rjpeg_frame]` | `frames_dir` | NEW. Asked only when `source_type=rjpeg_frame`. |
| `[loss_model]` | `module_w_dc` / `specific_yield_kwh_per_kw` / `tariff_usd_per_kwh` / `performance_ratio` | Inherited from customer profile (preferred) or asked. |
| `[pre_flight_gate]` | `bypass` / `bypass_reason` (legacy fixture seed) | NEW. Wizard offers to mark the site as a legacy fixture (bypass=true) for demo / prospect scaffolds; fresh sites leave the block empty for the preflight wizard to fill post-flight. |
| `[acquisition]` | `irradiance_w_per_m2` / `wind_avg_m_per_s` / `wind_gust_m_per_s` / `ambient_c_takeoff` / `ambient_c_landing` / `reflected_temp_c` / `notes` | Initialized to 0 / empty string. Filled by the preflight wizard post-flight; not asked at bootstrap. |

## Load-bearing decisions — resolved 2026-06-07 via AskUserQuestion

All four locked before any code per [[feedback-ask-before-code]].

1. **Q1 PS1 disposition = coexist + deprecate in docs.**
   `bin/tnv-new-site.ps1` stays working; the script header gains a
   deprecation banner pointing at `python -m tnv.wizard site`;
   `docs/customer-onboarding-process.md` Phase 4.1 updates to
   recommend the wizard first + the PS1 as the advanced /
   migration-friendly fallback. Matches the preflight wizard arc's
   "wizard primary, manual edit demotes to advanced" pattern from
   PR β (#110). Lowest disruption + preserves the runbooks
   external operators may already script around.

2. **Q2 wizard UX = interactive prompt for v1; `--from <template>`
   deferred.** Same stdlib `input()` + ANSI escape pattern as the
   preflight wizard. ~15 questions walking through `[site]` /
   `[customer]` / `[flight]` / `[detect]` / `[loss_model]` /
   `[pre_flight_gate]` (skipping `[acquisition]` — preflight
   wizard's job). Bulk-site provisioning via `--from <template>`
   deferred until a real customer driver surfaces; the preflight
   wizard arc taught us that defer-by-default beats
   over-engineering.

3. **Q3 vertical scope = solar only for v1.** Substation has a
   different `[detect]` schema (`modality = thermal_radiometric`
   vs solar's `source_type`), NERC CIP classification fields, and
   different mission-template defaults — doubling the question
   flow + the test surface for unclear demand. Substation ships
   in PR β if operator feedback justifies it. Methane /
   agriculture explicitly out of scope per ADR-0025 stewardship-
   mode posture.

4. **Q4 `short_id` generation = auto-generated with preview +
   override.** Wizard derives `<customer-slug>-<site-name-slug>-
   <flight-date>` (matches PS1's behaviour exactly), prints the
   result before writing, and accepts an override at a final
   confirmation prompt. Same auto-generation logic for
   `location_id` (`<customer-slug>-<site-name-slug>` — drop the
   date suffix). Reduces typo risk + lets operators preserve the
   one-off `permian-demo-block-a-2026-05-18` pattern the platform
   owner has used historically.

## Proposed phased plan (2 PRs)

### PR α — `python -m tnv.wizard site` interactive wizard ✅ SHIPPED (PR #118, 2026-06-07)

~400-500 LOC + tests as scoped; **as-shipped: 4 files, +1655 / -7
LOC, +24 new tests**. Clean first-try CI green on every shard. Two
PR-α-specific decisions confirmed via AskUserQuestion before code:
**Q1 short_id collision = refuse + suggest unique suffix**;
**Q2 [detect].source_type default = ask the operator at
bootstrap**.

**The wedge** is in. Full v1 wizard for solar PV site bootstrap.
No PS1 changes — coexist posture preserved.

- New `tnv/wizard/site.py` (~250-350 LOC). `SiteAnswers` frozen
  dataclass mirroring `WizardAnswers` from `preflight.py`. Pure
  `_project_to_toml(existing, answers) -> dict` mapping for unit-
  test coverage without stdin replay; the interactive `run_wizard`
  function orchestrates the question loop + the `[customer]`
  profile cascade + the final confirm-before-write step (matching
  PR α.1's pattern).
- New `tnv/wizard/site_defaults.py` (~50-80 LOC). Per-aircraft
  flight defaults (`M3T` → 40m AGL / 4.7cm GSD; `H30T` → 60m AGL
  / 5.0cm GSD; etc.) + the `[detect]` mission-id placeholder
  generator + the `[pre_flight_gate]` legacy-fixture seed
  helper.
- Subcommand wiring in `tnv/wizard/cli.py` — adds `site` to the
  dispatcher alongside `preflight`. CLI args: `--customer-slug` /
  `--customer-name` (mirroring PS1's parameter shape so PS1
  runbooks port mechanically); `--site-name`; `--capacity-mw`;
  `--flight-date`; `--legacy-fixture` (sets the bypass posture for
  demo / inherited sites).
- Question flow: `[site]` (name confirm, location string, CRS) →
  `[customer]` cascade summary (read-only display when slug
  supplied) → `[flight]` (date, pilot name + credential, aircraft,
  altitude AGL, thermal GSD, overlap, photogrammetry tool) →
  `[detect]` (source_type, sensor_calibration_id,
  calibration_date_utc; ortho_path or frames_dir per source_type)
  → confirm-before-write displays projected field list + auto-
  generated `short_id` + `location_id`.
- Audit-event extension: `operator.wizard_completed`'s
  `wizard_kind` field already supports `"site"` per the
  preflight arc's reserved-string list — no new audit event +
  no `KNOWN_EVENT_TYPES` update. PR β of the preflight arc
  documented this reservation, so the drift-guard test in
  `test_invariants.py` already accommodates the kind.
- Tests: ~20-25 in `tests/test_wizard_site.py`. Unit tests for
  the question → TOML projection (every field); stdin-driven
  E2E with `io.StringIO`-fed input + tmp_path-rooted customer
  profile fixture; "customer slug missing" path (ad-hoc); legacy-
  fixture path; `short_id` collision (existing site dir);
  confirm-decline path; audit-event emit verification.
- Updates `customers/_template/customer.toml` schema docstring to
  mention the wizard. No PS1 changes.

### PR β — PS1 deprecation banner + docs update ✅ SHIPPED (PR #119, 2026-06-07)

~50 LOC + ~30-50 LOC docs + ~5 tests as scoped; **as-shipped: 4
files, +494 / -4 LOC, +16 new drift-guards + 324-line operator
walkthrough**. Clean first-try CI green on every shard. One
PR-β-specific decision confirmed via AskUserQuestion before code:
**PS1 deprecation-banner severity = Write-Warning** (visible in
shells + surfaces in runbook logs without breaking exit codes
or hanging on stdin; standard PowerShell deprecation pattern).

**The cleanup layer** is in. Closes the loop on Q1's "coexist +
deprecate in docs" decision.

- `bin/tnv-new-site.ps1`: 6-line `Write-Warning` banner at the top
  of the script execution path pointing at
  `python -m tnv.wizard site`. PS1 continues to function; the
  banner is informational.
- `docs/customer-onboarding-process.md` Phase 4.1: rewrite to
  recommend the wizard; demote the PS1 example to a "legacy /
  migration" subsection. ~20-30 lines of doc churn.
- `docs/operator/site-bootstrap.md` (NEW) — operator-facing
  walkthrough modeled on
  `docs/operator/audit-dashboard.md` (the PR δ of the dashboard
  arc shipped this pattern). Quick-start, question-by-question
  reference, the customer-profile cascade explanation, the
  per-aircraft defaults table, an example transcript, and a
  troubleshooting table.
- Tests: ~3-5 in `tests/test_site_bootstrap_docs.py` — drift-
  guard that the new operator docs page exists + carries the
  `python -m tnv.wizard site` command string + lists every aircraft
  in the per-aircraft defaults table.

## Open scope questions — decide before each PR lands

For PR α:

1. **Existing-`short_id` collision posture**: when the operator
   types a site name that derives to an existing `sites/<short_id>/`
   directory, what wins? Three options:
   - **(a)** Refuse + suggest a unique suffix.
   - **(b)** Overwrite scaffolding (PS1's current behaviour, with a
     Y/N prompt).
   - **(c)** Refuse + offer to mark the existing site as a
     re-flight (which would create `sites/<short_id>-re-N/`
     instead).
   Recommend **(a)** — refuse with a useful error. Overwriting
   risks an operator clobbering a real site's analysis/ outputs;
   the re-flight semantics belong with the YoY arc's
   `location_id` field, not the bootstrap wizard.

2. **`[detect]` source_type default**: PS1 doesn't write
   `[detect]` at all; the in-place default depends on which
   pipeline the operator runs next. Two options:
   - **(a)** Ask the operator at bootstrap time; default to
     `validated_ortho` (the production path).
   - **(b)** Default to `validated_ortho` without asking + let the
     operator switch via the `[detect]` block at analyze time.
   Recommend **(a)** — asking is one extra question for
   immediate downstream-pipeline clarity. The preflight wizard
   already established the pattern of "ask, don't assume."

For PR β:

3. **PS1 deprecation banner severity**: should the banner be a
   `Write-Warning` (visible but non-blocking), a `Write-Host` (info-
   only, doesn't fire `$WarningPreference`), or interactive
   ("Press Enter to continue using PS1; Ctrl+C to switch to
   wizard")? Recommend `Write-Warning` — visible enough that
   automated runbooks surface it in logs without breaking the
   script's exit code or hanging.

## Recommended starting move

**PR α** is the right starting move because it (a) commits zero
PS1 changes (Q1 = coexist), (b) ships the full v1 wizard which
the docs update in PR β references, and (c) is the larger
implementation (~400-500 LOC + ~25 tests) so it benefits from
landing first with the full question-flow validation. PR β is
mechanical once PR α has shipped — the deprecation banner + docs
update are both small + isolated.

All four arc-level load-bearing decisions are resolved in this
memo; the two PR-α-specific open questions are both "lean toward
the recommendation" tier — surface via AskUserQuestion at PR α
start if you want them locked.

**Concrete shape for PR α**:

- Branch: `feat/terranova-wizard-site-bootstrap`.
- File layout: `tnv/wizard/site.py` (~250-350 LOC) +
  `tnv/wizard/site_defaults.py` (~50-80 LOC); `tnv/wizard/cli.py`
  edit (~30 LOC) wiring the subcommand.
- Tests: 20-25 in `tests/test_wizard_site.py`.
- PR body: reference this memo + the audit-dashboard
  `[detect].tenant_id` gap as the load-bearing driver; call out
  that PR β closes the PS1-coexist loop with the deprecation
  banner + docs.

## Total estimated effort

2 PRs × 1-2 sessions each = **~2-3 focused sessions**. PR α is the
larger of the two (~400-500 LOC + ~25 tests); PR β is the polish
(~50 LOC + ~30-50 LOC docs + ~5 tests). Smaller than the
audit-log dashboard arc (5 PRs over a single session); comparable
to the preflight wizard arc (PR α + PR β = ~2 sessions).

## Related work / references

- **PR #106 + #107 + #110 (operator-wizard arc)** — established
  the wizard pattern + the stdlib-only posture + the audit-event
  `operator.wizard_completed` (event #37) the site wizard reuses.
  `docs/scoping/operator-wizard-arc-2026-06-06.md` for the
  load-bearing decisions.
- **PR #89 + #90 (YoY trend arc)** — introduced `[site].location_id`
  + `tnv.site_history.derive_location_id_from_short_id`. The
  wizard writes `location_id` directly so re-flights work by
  design rather than by trailing-date-regex accident.
- **PR #112-#116 (audit-log dashboard arc)** — the
  `[detect].tenant_id` gate that the bootstrap wizard now fills
  at site-creation time rather than leaving as a post-bootstrap
  hand-edit. `docs/scoping/audit-dashboard-arc-2026-06-07.md` for
  the gate details.
- **`bin/tnv-new-site.ps1`** — the legacy scaffolder this arc
  coexists with + eventually deprecates.
- **`customers/_template/customer.toml`** — the 116-line customer
  profile schema the wizard's `[customer]` cascade reads.
- **`docs/customer-onboarding-process.md`** Phase 4.1 — the
  customer-onboarding SOP that references the PS1; PR β updates
  this to recommend the wizard.
- **ADR-0025 (strategic-focus pivot)** — solar + substation in-
  focus. Q3 = "solar only for v1" inherits this; substation
  bootstrap waits for PR β if a real driver surfaces.
- **[[feedback-ask-before-code]]** — all four load-bearing
  decisions resolved via AskUserQuestion before any code.
- **[[feedback-small-bite-prs]]** — 2 PRs at ~50 / ~400-500 LOC
  each, both inside the sweet spot. Resist while-I'm-here scope-
  creep (e.g. don't bundle the customer-onboarding wizard into
  PR β; it's a separate future arc).
