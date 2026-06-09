# Operator-wizard customer-onboarding arc — scoping memo

**Status:** ✅ **ARC COMPLETE.** Both PRs shipped (PRs #124 +
#125, 2026-06-08). PR β (#125) closed the arc. All four arc-
level + four per-PR load-bearing decisions resolved 2026-06-08
via AskUserQuestion before any code (arc-level four below;
per-PR resolutions recorded in each PR's section):
**Q1 session shape = single-session for v1**
(matches existing wizards' shape; operators run during Phase 3.4
post-call transcription like PS1 today; pause/resume is a
deferred PR γ if operator feedback justifies driving the wizard
live during the intake call);
**Q2 UX persona = operator-facing + inline `CUSTOMER-INTAKE.md`
framing as prompt context** (matches existing wizard prompts +
the Phase 3.4 SOP; each TOML field's prompt shows the
corresponding intake-form question text so the operator
transcribing post-call can match the form's framing to the
platform's field);
**Q3 paper-form integration = both — companion paper form +
wizard auto-generates a transcription record** at
`customers/<slug>/onboarding-transcript-<date>.md`. Paper form
stays canonical (section 10 free-form context + sign-off
signatures + the high-level site-list table that doesn't fit
customer.toml's schema); the wizard adds a markdown transcript
capturing the operator-typed answers so the audit trail for
customer.toml writes lives next to the file;
**Q4 slug derivation = auto-derived from legal_name with preview
+ override** (matches the site wizard's Q4 resolution exactly —
derive `<legal-name-slugified>`, show before write, accept an
override at confirm. Reduces typo risk; lets operators pick a
shorter strategic slug without committing to one accidentally).
**Date:** 2026-06-08 (memo).
**Driver:** Three converging signals from the late-2026-06-07
arc-closure cluster:

1. **Solar + substation site-wizard arcs both closed**
   (#117-#119 + #120-#122). The wizard family now covers two
   of three operator-facing scaffolders; `bin/tnv-new-customer.
   ps1` is the remaining legacy script + the customer.toml
   schema is materially richer than site.toml (~124 lines, 14
   tables vs site.toml's 7 blocks). Hand-edit failure modes are
   correspondingly worse.
2. **The substation arc surfaced
   `[substation_defaults].nerc_cip_default`** as an optional
   customer.toml extension (#121). The site-wizards now read
   customer.toml as a cascade source for technical / economics
   / branding / NERC CIP defaults; an incomplete customer.toml
   silently breaks the downstream wizards' cascade quality. The
   customer wizard is the first chance to validate the customer
   profile schema end-to-end before any site bootstraps against
   it.
3. **The customer-onboarding SOP at `docs/customer-onboarding-
   process.md` Phase 3.4** explicitly says "Transcribe the
   structured fields from CUSTOMER-INTAKE.md into customer.toml"
   — a manual transcription step that's error-prone + has no
   audit trail. The wizard closes the structured-transcription
   loop + emits an `operator.wizard_completed` audit event
   per the existing arc pattern.

## Honest scope statement — read first

**Medium scope, 2 PRs / ~2-3 focused sessions.** Heavier than
solar's site-wizard arc but lighter than substation's because:

- **The customer.toml schema is broader** (14 tables vs site's 7
  or substation's 10) but **shallower** (no per-modality dispatch,
  no NERC CIP safety gate). The full field count is ~50 across
  the 14 tables; most are scalar + cleanly map to single
  prompts.
- **No load-bearing safety gate** — customer profiles don't have
  a "never silently classify" field analogous to NERC CIP. The
  wizard's confirm-before-write step covers the lesser-stakes
  fields.
- **The cascade direction is inbound, not outbound** — the
  customer wizard *writes* the cascade target; site +
  substation wizards *read* from it. The schema is therefore
  the load-bearing thing to get right; the wizard's job is
  faithful transcription.
- **Section 10 free-form context** is the load-bearing
  CUSTOMER-INTAKE.md content (the SOP explicitly calls it
  load-bearing); the wizard skips this field on the structured
  side + relies on the paper form continuing to carry it.

The **load-bearing structural choice** is whether the wizard
runs single-session post-call (matching today's SOP Phase 3.4)
or multi-session during-call (a UX shift). Q1 = single-session.
Live-during-call ships in PR γ if operator feedback justifies
the persistence + resume mechanics.

**Out of scope for this arc**: replacing `CUSTOMER-INTAKE.md` (Q3
keeps it canonical); multi-session pause/resume (Q1 defers);
sibling PowerShell scripts `bin/tnv-customer-status.ps1` +
`bin/tnv-customer-demo.ps1` (different surfaces — status
dashboard + Streamlit demo respectively); customer-side
self-onboarding portal (separate arc; would need real
authentication per ADR-0031 forward work).

## Investigation findings (2026-06-08)

### What `bin/tnv-new-customer.ps1` does today (116 lines)

| Stage | Behavior |
|---|---|
| CLI shape | `tnv-new-customer.ps1 -CustomerName <name> [-Slug <slug>] [-Force]` |
| Slug derivation | Auto-derives from `CustomerName` via the same `-replace` chain solar/substation wizards use; matches `^[a-z0-9-]+$` validation. |
| Force flag | `-Force` overwrites existing `customers/<slug>/`. PS1 deletes recursively + re-scaffolds. |
| Template copy | Recursive copy of `customers/_template/` to `customers/<slug>/`. |
| Subdirs | Creates `notes/` + `contracts/` (latter with `.gitignore` excluding all files). |
| customer.toml edit | String-replaces three placeholder fields: `legal_name`, `slug`, `date_onboarded`. **No other fields are written.** |
| Onboarding notes seed | Writes starter `notes/<date>-onboarding.md` with sections for who-participated / takeaways / decisions / open-questions / next-touchpoint. |
| Next-steps output | Prints fill-in-CUSTOMER-INTAKE.md + transcribe-to-customer.toml + drop-logo + run-tnv-new-site.ps1 hints. |

### What `bin/tnv-new-customer.ps1` does NOT do (the gaps the wizard fixes)

1. **Fills exactly 3 of ~50 customer.toml fields** — the remaining
   ~47 fields stay at their `customers/_template/customer.toml`
   placeholders (mostly empty strings, zero values, or `false`
   booleans). The operator has to hand-edit every other field.
2. **No validation against the schema** — operators can leave
   `[economics_defaults].tariff_usd_per_kwh = 0.052` (template
   default) when the customer's actual PPA is materially
   different; the cascade into site wizards then propagates the
   wrong value to every site.
3. **No audit-event emit** — `operator.wizard_completed` (event
   #37) doesn't fire for PS1-bootstrapped customers, so the
   audit-log dashboard has no record of who created which
   customer profile when.
4. **No paper-form → TOML guidance** — the operator has to
   know which intake-form section maps to which TOML field
   (the form has 11 sections; the TOML has 14 tables; the
   mapping is not 1:1).
5. **No substation-defaults block** — the
   `[substation_defaults].nerc_cip_default` field introduced
   at #121 is optional but materially affects substation
   wizard ergonomics; PS1 has no awareness of it.
6. **No transcript record** — the SOP's Phase 3.4 step
   "Transcribe the structured fields from CUSTOMER-INTAKE.md
   into customer.toml" leaves no trace of who did the
   transcription, when, or against which version of the form.

### `customer.toml` schema (14 top-level tables, ~50 fields)

| Block | Fields | Notes |
|---|---|---|
| `[identity]` | 8 | legal_name, trade_name, slug, naics, master_agreement, nda_on_file, date_onboarded, website / HQ_address (paper form only — not in TOML today). |
| `[contacts.primary]` | 4 | name / title / email / phone. |
| `[contacts.technical]` | 4 | same shape. |
| `[contacts.billing]` | 8 | name / email / phone / billing_address / ap_email / po_required / payment_terms / (paper-form-only: tax-exempt). |
| `[portfolio]` | 5 | total_sites / total_capacity_mw / recurring_inspections / inspection_cadence / storm_response_oncall. |
| `[technical_defaults]` | 9 | module_technology / module_w_dc / mounting / dc_architecture / module_level_monitoring / mlpe_vendor / scada_platform / string_addressing_convention. |
| `[economics_defaults]` | 4 | tariff_usd_per_kwh / specific_yield_kwh_per_kw / performance_ratio / currency. |
| `[branding]` | 4 | logo_path / co_brand_on_cover / report_color_accent / custom_footer_text. |
| `[report_preferences]` | 7 | formats / include_executive_summary / include_compliance_section / include_methodology_section / include_per_inverter_heatmap / anonymize_for_marketing / custom_sections / naming_convention. |
| `[severity_thresholds]` | 1 + per-class overrides | override_iec_defaults gate + optional per-class blocks. |
| `[delivery]` | 6 | method / secure_link_ttl_days / customer_s3_bucket / customer_s3_path / delivery_sla_hours / weekend_delivery_ok. |
| `[operations]` | 7 | site_access_notes / preflight_notification_to / notification_lead_time_h / airspace_coordination / loto_required / insurance_certificate_required / additional_insured. |
| `[compliance]` | 6 | require_iec_62446_3 / require_iea_pvps_t13_10 / additional_standards / jurisdiction / data_residency_required / retention_period_years. |
| `[notes]` | 3 | onboarding_summary / known_pain_points / buying_decision_driver. |
| `[substation_defaults]` (NEW per #121) | 1 | nerc_cip_default — optional. |

### `CUSTOMER-INTAKE.md` paper form (270 lines, 11 sections)

| Section | What it covers | TOML target |
|---|---|---|
| 0. Intake meta | Date / lead / participants / stage | None — paper-only metadata |
| 1. Customer identity | Legal name / trade / slug / NAICS / MSA / dates / website / HQ | `[identity]` + paper-only website/HQ |
| 2. Contacts | Primary / technical / billing | `[contacts.*]` |
| 3. Portfolio | Total sites / cadence / storm-response + site-list table | `[portfolio]` + paper-only site list |
| 4. Technical context | Module tech / mounting / SCADA / addressing convention | `[technical_defaults]` |
| 5. Site-level economics | Tariff / yield / PR / currency | `[economics_defaults]` |
| 6. Branding | Logo / colors / footer / co-brand | `[branding]` |
| 7. Delivery | Method / SLA / portal preferences | `[delivery]` + `[report_preferences]` |
| 8. Operations | Site access / notifications / LOTO / insurance | `[operations]` |
| 9. Compliance & data | IEC / data residency / retention | `[compliance]` |
| 10. Context & relationship notes | **Free-form** | `[notes]` partially; rest paper-only (load-bearing per SOP) |
| 11. Sign-off | Signatures | Paper-only |

The mapping is mostly 1:1 at the section level but the
field-level mapping has ~5 paper-only fields (HQ address, site-list
table, sign-off signatures, intake meta) the wizard skips by
design.

### How site + substation wizards consume customer.toml

| Cascade source field | Site wizard | Substation wizard |
|---|---|---|
| `[identity].legal_name` | `[customer].name` | `[customer].name` |
| `[branding].logo_path` | `[customer].logo_path` | `[customer].logo_path` |
| `[technical_defaults].module_w_dc` | `[loss_model].module_w_dc` | — (substation has no loss_model) |
| `[economics_defaults].specific_yield_kwh_per_kw` | `[loss_model].specific_yield_kwh_per_kw` | — |
| `[economics_defaults].tariff_usd_per_kwh` | `[loss_model].tariff_usd_per_kwh` | — |
| `[economics_defaults].performance_ratio` | `[loss_model].performance_ratio` | — |
| `[portfolio].inspection_cadence` | (display-only) | (display-only) |
| `[substation_defaults].nerc_cip_default` | — | NERC CIP prompt context (still typed explicitly) |

Incomplete customer profiles silently degrade the site wizards'
cascade quality. The customer wizard's value-add is enforcing the
fill discipline at customer-creation time + emitting an audit
event for the creation.

## Load-bearing decisions — resolved 2026-06-08 via AskUserQuestion

All four locked before any code per [[feedback-ask-before-code]].

1. **Q1 session shape = single-session for v1.** Matches existing
   wizards' shape (preflight / site / substation are all
   single-session). Operators run during Phase 3.4 post-call
   transcription like PS1 today. Pause/resume is a deferred
   PR γ — ships only if operator feedback shows live-during-call
   use justifies the partial-state persistence + resume logic.

2. **Q2 UX persona = operator-facing + inline `CUSTOMER-INTAKE.md`
   framing as prompt context.** For each TOML field, the wizard's
   prompt shows the corresponding intake-form question text so
   the operator transcribing post-call can match the form's
   framing to the platform's field. Strict validation matches
   the preflight / site / substation wizards. The intake form's
   `## N. <section>` headings drive the wizard's section
   ordering so the operator can navigate post-call sequentially.

3. **Q3 paper-form integration = both — companion paper form +
   wizard auto-generated transcription record.** Paper form
   stays canonical (section 10 free-form context, sign-off
   signatures, the site-list table don't fit customer.toml's
   schema; the SOP explicitly calls section 10 load-bearing).
   The wizard auto-generates
   `customers/<slug>/onboarding-transcript-<date>.md` next to
   customer.toml capturing the operator-typed answers in
   markdown form. The transcript carries: the date / operator /
   slug derivation context, every field grouped by intake-form
   section, a "skipped" marker for paper-only fields, the
   sign-off lines from section 11 left blank (operator
   countersigns separately). Audit trail for customer.toml
   writes lives next to the file; future schema migrations have
   a forensic record of what was set when.

4. **Q4 slug derivation = auto-derived from `legal_name` with
   preview + override.** Matches the site wizard's Q4 resolution
   exactly. Wizard derives `<legal-name-slugified>` (same
   `tnv.wizard._common.slugify` helper); shows the operator the
   result at the confirm-before-write step + accepts an override
   ("Slug derived as 'acme-energy-holdings'. Accept [a] / type
   override [type new slug] / abort [c]: "). Slugs are immutable
   after creation so the wizard checks for collision before
   accepting the override.

## Proposed phased plan (2 PRs)

### PR α — `python -m tnv.wizard customer` interactive wizard ✅ SHIPPED (PR #124, 2026-06-08)

~600-750 LOC + tests as scoped; **as-shipped: 4 files, +2137 / -11
LOC, +31 new tests**. Clean first-try CI green on every shard.
Three PR-α-specific decisions confirmed via AskUserQuestion
before code: **Q1 slug override = two-step prompt** (`Accept?
[Y/n/c]` + override prompt on `n`); **Q2 transcript format = one
section per intake-form section, Q/A table**; **Q3 force-overwrite
= refuse + require manual archive** (`--force` accepted but
rejected).

**The wedge** is in. Full v1 wizard for customer-profile bootstrap.
Coexist posture preserved — `bin/tnv-new-customer.ps1` stays
untouched.

- New `tnv/wizard/customer.py` (~450-550 LOC). `CustomerAnswers`
  frozen dataclass with the ~50 fields grouped by intake-form
  section to keep field-list maintenance manageable. Pure
  `_project_to_toml(answers) -> dict` for unit-test coverage
  without stdin replay; pure
  `_project_to_transcript(answers, slug, today_date) -> str`
  for the Q3 transcription-record artifact (markdown body).
  `run_wizard` orchestrates the cascade + question loop + the
  slug-derivation step (Q4) + the confirm-before-write step +
  the dual-write (customer.toml + transcript markdown).
- New `tnv/wizard/customer_defaults.py` (~80-100 LOC). Canonical
  defaults per field per the existing template (mostly empty
  strings / zeros / false but the wizard surfaces them as the
  prompt defaults). Per-field intake-form-section question text
  inlined as the `_PROMPT_CONTEXT` map per Q2.
- `tnv/wizard/_common.py` extension. No major changes —
  `slugify`, `today_iso_date`, `ask_string`, `ask_float`,
  `ask_choice` already exported from the substation arc's
  extraction. The customer wizard reuses them as-is.
- `tnv/wizard/cli.py` edit (~50 LOC). New `customer` subcommand
  alongside `preflight` + `site` + `substation`. CLI args:
  `--customer-name` (required) + `--slug-override` (optional) +
  `--repo-root` (defaults to cwd) + `--force` (matches PS1's
  `-Force`; same overwrite-with-confirmation posture).
- Question flow walks the 11 intake-form sections **in order**
  so the operator transcribing post-call can navigate the form
  sequentially. Sections 0 + 11 are paper-only (intake meta +
  sign-off); the wizard skips them. Section 10 (free-form
  context) maps to `[notes]`'s three fields but the wizard
  surfaces the full paper-form text as the prompt context.
- Subdirs created: `notes/` + `contracts/` (with `.gitignore`)
  matching PS1's behaviour exactly so the cascade into existing
  operator workflows is mechanical.
- Audit emit: `operator.wizard_completed` with
  `wizard_kind="customer"` + `domain="platform"` (no per-site
  domain context; customer creation is platform-level). No
  `KNOWN_EVENT_TYPES` update — kind reserved in the preflight
  arc's narrative.
- Tests: ~35-40 in `tests/test_wizard_customer.py`. Unit tests
  for `_project_to_toml` (every field; every section);
  stdin-driven E2E with `io.StringIO`-fed input + tmp_path-
  rooted repo fixture; slug-collision-with-existing-customer
  refuses + suggests an override; slug-derivation override
  path; confirm-decline; force-overwrite (matches PS1's Force
  posture); transcript-markdown-write + content drift-guard
  (mirrors the audit-dashboard's saved-config drift-guard
  pattern); audit-event emit verification; missing template
  directory raises FileNotFoundError.

### PR β — PS1 deprecation + customer-onboarding SOP rewrite + operator walkthrough ✅ SHIPPED (PR #125, 2026-06-08)

~50 LOC docs + ~5 tests as scoped; **as-shipped: 4 files, +737
/ -13 LOC, +25 drift-guards + 488-line operator walkthrough**.
Clean first-try CI green on every shard. One PR-β-specific
decision confirmed via AskUserQuestion before code: **Q1 Phase
3.3/3.4 consolidation = collapse to a single Phase 3.3** (the
wizard's confirm-before-write + audit emit + transcript cover
the forensic question that motivated the original split).

**The cleanup layer** is in. Closes the docs loop matching the
solar + substation PR β pattern.

- `bin/tnv-new-customer.ps1`: 6-line `Write-Warning` banner at
  the top of the script execution path pointing operators at
  `python -m tnv.wizard customer` + `docs/operator/
  customer-onboarding.md`. PS1 continues to function; the
  banner is informational. Matches the solar PR β +
  substation PR β banner pattern verbatim.
- `docs/operator/customer-onboarding.md` (NEW) — operator-
  facing walkthrough modeled on `docs/operator/site-bootstrap.md`
  + `docs/operator/substation-bootstrap.md`. Sections: Quick
  start, When to use this wizard vs the site/substation
  wizards, Intake-form mapping (the table from the
  Investigation section above), Question flow, Slug derivation
  + collision posture, Transcription record + audit trail,
  Example transcript, Subdirectory scaffold, Audit-event
  emit (`wizard_kind=customer`), Migrating from PS1,
  Troubleshooting.
- `docs/customer-onboarding-process.md` Phase 3.3 + 3.4
  rewrite: 3.3 invokes `python -m tnv.wizard customer`; 3.4
  collapses (the wizard replaces the manual transcription +
  emits the audit event). PS1 demoted to a Legacy / migration
  subsection.
- Tests: ~5 in `tests/test_customer_onboarding_docs.py` —
  drift-guard that the new operator docs page exists +
  carries the `python -m tnv.wizard customer` command string +
  references the transcription record + that PS1 banner +
  Phase 3.3/3.4 callouts mention both wizards.

## Open scope questions — decide before each PR lands

For PR α:

1. **Slug-override syntax at confirm**: at the confirm-before-write
   step, how does the operator override the derived slug? Two
   options:
   - **(a)** A single confirmation prompt with three options:
     "[a]ccept / [type new slug] / [c]ancel" — operator types
     a new slug inline, or hits 'a' to accept, or 'c' to abort.
   - **(b)** A two-step prompt: first ask "accept derived slug?
     [Y/n/c]", then if 'n', ask for the override slug.
   Recommend **(b)** — cleaner UX + matches the confirm-before-
   write step's shape in the existing wizards. Surface via
   AskUserQuestion at PR α start if you want it locked.

2. **Transcript markdown format**: Q3's transcript record could be
   structured two ways:
   - **(a)** One section per intake-form section, with the
     wizard's prompt + operator's answer in a `| Q | A |` table.
     Closest to the paper form's shape; easiest to cross-
     reference during a sign-off review.
   - **(b)** One section per TOML block, with the dotted-path
     field + value in a markdown list. Closest to customer.toml's
     shape; easiest to spot drift between paper form + TOML.
   Recommend **(a)** — operator review pairs paper form +
   transcript visually; matching the form's shape helps the
   review. Surface at PR α start.

3. **Force-overwrite behavior**: PS1's `-Force` deletes the
   existing customer dir recursively. The wizard's analogue
   has two postures:
   - **(a)** Match PS1: `--force` deletes recursively + re-
     scaffolds.
   - **(b)** Refuse to delete; require operator to manually
     archive the existing `customers/<slug>/` directory first.
     Safer; preserves notes / contracts / sign-off PDFs.
   Recommend **(b)** — slug collision is rare enough that a
   manual archive step is cheap; clobbering an active
   customer's notes folder is an accident that costs trust.
   Surface at PR α start.

For PR β:

4. **Phase 3.3 / 3.4 SOP consolidation**: today the SOP has two
   separate steps (scaffold + transcribe). The wizard
   consolidates both — should the SOP rewrite collapse to one
   step (Phase 3.3, "Run the wizard") or keep the two-step
   structure for legibility? Recommend single step; the
   wizard's audit-event emit + transcript record cover the
   "what was transcribed when" forensic question.

## Recommended starting move

**PR α** is the right starting move because it (a) commits zero
PS1 changes (Q1 = coexist), (b) ships the full v1 wizard which
the docs update in PR β references, and (c) is the larger
implementation (~600-750 LOC + ~35-40 tests) so it benefits from
landing first with the full question-flow validation. PR β is
mechanical once PR α has shipped — the deprecation banner +
operator walkthrough + Phase 3.3/3.4 rewrite are all small +
isolated.

All four arc-level load-bearing decisions are resolved in this
memo; the three PR-α-specific open questions are all "lean
toward the recommendation" tier — surface via AskUserQuestion
at PR α start if you want them locked explicitly.

**Concrete shape for PR α**:

- Branch: `feat/terranova-wizard-customer-onboarding`.
- File layout: `tnv/wizard/customer.py` (~450-550 LOC) +
  `tnv/wizard/customer_defaults.py` (~80-100 LOC);
  `tnv/wizard/cli.py` edit (~50 LOC) wiring the subcommand.
- Tests: 35-40 in `tests/test_wizard_customer.py`.
- PR body: reference this memo + the audit-trail gap (PS1
  fills 3 of ~50 fields; no audit event) as the load-bearing
  driver; call out that PR β closes the docs loop.

## Total estimated effort

2 PRs × 1-2 sessions each = **~2-3 focused sessions**. PR α is
heavier than the solar arc's PR α (~600-750 LOC vs ~400-500)
because the question flow is materially longer (~50 fields vs
~15) + adds the transcript-record write path; PR β is roughly
the same shape as solar's / substation's PR β (~30-50 LOC docs
+ ~5 tests). Comparable to the substation arc when scaled for
the broader-but-shallower schema.

## Related work / references

- **PR #117 + #118 + #119 (solar site-wizard arc)** —
  established the wizard pattern + the cascade-from-customer-
  profile mechanism the customer wizard's output feeds. The
  customer wizard's slug-derivation Q4 mirrors solar's Q4
  resolution.
- **PR #120 + #121 + #122 (substation site-wizard arc)** —
  established the `[substation_defaults]` customer.toml
  extension + the per-vertical subcommand pattern + the
  `tnv/wizard/_common.py` extraction the customer wizard
  reuses.
- **PR #106 + #107 + #110 (preflight wizard arc)** —
  established the question-flow + confirm-before-write +
  audit-event-emit patterns.
- **`bin/tnv-new-customer.ps1`** — the legacy scaffolder this
  arc coexists with + eventually deprecates.
- **`customers/_template/customer.toml`** — the 124-line
  customer profile schema the wizard's projection mirrors.
- **`customers/_template/CUSTOMER-INTAKE.md`** — the 270-line
  paper intake form; Q3 keeps it canonical + the wizard
  prompts surface its section structure inline.
- **`docs/customer-onboarding-process.md`** Phase 3.3 + 3.4 —
  the SOP that references the PS1; PR β rewrites these to
  recommend the wizard.
- **ADR-0025 (strategic-focus pivot)** — solar + substation
  in-focus. The customer wizard is modality-agnostic + scoped
  at the platform level, so the pivot's vertical focus
  doesn't constrain the arc.
- **[[feedback-ask-before-code]]** — all four load-bearing
  decisions resolved via AskUserQuestion before any code.
- **[[feedback-small-bite-prs]]** — PR α at ~600-750 LOC is
  the upper end of the sweet spot; the question flow is
  irreducible given the schema's breadth. PR β well inside.
