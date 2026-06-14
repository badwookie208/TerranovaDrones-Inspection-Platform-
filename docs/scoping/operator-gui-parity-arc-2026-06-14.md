# Operator-GUI parity arc — scoping memo

**Status:** ✅ **ARC COMPLETE.** All three PRs shipped 2026-06-14:
PR α (audit-dashboard Qt panel) as #141, PR β (customer-form
§4-10 + substation block + ValidationHintWidget) as #142, PR γ
(stewardship NAICS callout) as the current PR. 3 PRs proposed:
PR α (audit-dashboard Qt panel ✅), PR β (customer-form schema
extension ✅), PR γ (stewardship NAICS callout ✅).
Each load-bearing arc-level decision resolved 2026-06-14 via
AskUserQuestion before any code per [[feedback-ask-before-code]]:
**Q1 arc shape = one umbrella arc, 3 PRs in dependency order**
(audit first, customer-form second, NAICS callout third —
NAICS reuses the validation-hint widget pattern PR β
establishes);
**Q2 audit panel strategy = full Qt port** (native widgets that
call `tnv.audit_dashboard` primitives directly, not a
subprocess wrapper — preserves the existing `audit.py`
auto-tail pattern + responsive interaction + offline-safe);
**Q3 customer-form strategy = extend in place** (add tabs for
blocks 5-14 alongside existing block-1-4 tabs — preserves
operator muscle memory; doesn't replace the form with a
multi-step wizard).
**Date:** 2026-06-14.
**Driver:** During the 2026-06-14 session the platform owner
asked "have all the features of this platform been included
into the operator's GUI". Investigation surfaced concrete
gaps: the operator GUI (`terranova_operator/`) was built before
the audit-dashboard arc (#112-#116), the customer-onboarding
wizard arc (#123-#125), and the stewardship-mode enforcement
arc (#130-#134); recent CLI features are not yet exposed in
the GUI. The audit-dashboard scoping memo
(`docs/scoping/audit-dashboard-arc-2026-06-07.md`) even
flagged this explicitly: "the Qt operator-panel wrapping is a
separate future arc; today every query is scripted." This arc
is that follow-up.

## Honest scope statement — read first

**Small-to-medium arc, 3 PRs / ~3 focused sessions.** Comparable
in scope to the audit-dashboard arc's PRs β + γ + δ combined —
each PR ports a specific CLI feature into the Qt surface. No
new schemas; no new audit events; no new arc-level decisions
beyond the three already resolved above.

The **load-bearing structural choice** is that this arc closes
CLI→GUI gaps only, never the reverse. The GUI's own features
that have no CLI equivalent (adaptive AI assistant panel,
field tablet intake screen, audit-log auto-tail via
`QFileSystemWatcher`) remain GUI-only by design — they're
operator-experience surfaces that don't make sense headless.

## Investigation findings (2026-06-14)

### CLI features missing from the GUI

| Feature | CLI surface | GUI status | Arc PR |
|---|---|---|---|
| Audit-dashboard cross-site walker (`--cross-tenant`) | `tnv.audit_dashboard query --cross-tenant` | Single-site tail only via `audit.py` | PR α |
| Audit-dashboard saved queries (4 platform-level) | `list-queries` / `run <name>` | Not exposed | PR α |
| Audit-dashboard nested `--details.<path>` filter | `query --details.foo.bar value` (PR γ #115) | Not exposed | PR α |
| Audit-dashboard CSV export with auto-flattened details | `query --format csv` | Not exposed (Qt panel shows tables) | PR α |
| Audit-dashboard meta-audit emit | `audit_dashboard.query_run` event #38 | Doesn't fire from GUI queries | PR α |
| Customer-wizard schema (14 blocks) | `tnv.wizard customer` — 1066 LOC | `customer_form.py` — 451 LOC, blocks 1-4 only | PR β |
| Customer-wizard NAICS callout (211/213/111/112) | Inline stewardship-mode note at NAICS prompt (PR #132) | NAICS is a plain `QLineEdit` with no validation hint | PR γ |
| Top-level launcher categorization (Setup/Run/Deliver/Status) | `python -m tnv` picker (PR #137) | GUI nav has 5 entries with its own organization | **out of scope** |

### GUI-only features (no CLI equivalent) — out of scope by design

- Adaptive AI assistant panel + calibration narrator + approval
  dialog (arc #94-#98). Operator-experience surface; doesn't
  fit a headless CLI.
- Field tablet intake screen
  (`intake_panels/field_tablet.py`). Operator-experience
  surface.
- Audit-log auto-tail via `QFileSystemWatcher`. Stays in the
  GUI; PR α extends the same panel without replacing the
  auto-tail.

### Top-level launcher categorization — out of scope (why)

The CLI launcher's categorization (Setup / Run / Deliver /
Status) is a CLI-discoverability device. The GUI nav already
exists with 5 entries (Customers / Sites & Inspections / New
Inspection / Dashboard / Audit) that follow the operator's
mental model. Reorganizing the GUI nav to match the CLI
categories would disrupt established muscle memory for
marginal value. The GUI nav stays as-is.

## Load-bearing decisions — resolved 2026-06-14 via AskUserQuestion

All three locked before any code per [[feedback-ask-before-code]].

1. **Q1 arc shape = one umbrella arc, 3 PRs in dependency
   order.** Single arc memo (this file) covering all three
   gaps. PR α first (largest delta; standalone value). PR β
   second (depends on PR α's validation-hint widget pattern
   for the new tabs' field validators). PR γ last (smallest;
   reuses PR β's widget pattern for the NAICS callout). Each
   PR inside the [[feedback-small-bite-prs]] sweet spot.

2. **Q2 audit panel strategy = full Qt port.** Native PySide6
   widgets that import + call `tnv.audit_dashboard`
   primitives directly. NOT a subprocess wrapper. Preserves
   the existing `audit.py` panel's `QFileSystemWatcher`
   auto-tail pattern; stays responsive; offline-safe (no
   subprocess overhead per query). Drift-guard required: a
   test that imports the new audit panel + asserts every CLI
   subcommand has a corresponding GUI handler so a CLI-only
   feature addition can't silently bypass the GUI port.

3. **Q3 customer-form strategy = extend in place.** Add tabs
   for blocks 5-14 alongside the existing block-1-4 tabs.
   Preserves operator muscle memory. Reuses existing field
   widgets where possible. New validation-hint widget pattern
   (introduced for the NAICS callout in PR γ) is established
   here to handle the wizard's stewardship + IEC field
   warnings.

## Proposed phased plan (3 PRs)

### PR α — Audit-dashboard Qt panel parity ✅ SHIPPED 2026-06-14 (PR #141)

**The biggest delta.** Three CLI features ported natively to the
existing `audit.py` panel (final shape was four — CSV export
counted separately).

**As shipped (1445 LOC across 6 files):**

- `terranova_operator/screens/audit.py` — extended with:
  - Saved-queries dropdown populated from
    `tnv.audit_dashboard.saved_queries.load_queries`;
    repopulates on every refresh per Q1 (refresh-on-every-open)
    so a TOML edit between sessions is immediately visible.
  - Cross-tenant toggle (mirrors `--cross-tenant`) + operator-
    name field (mirrors `--operator`); refresh button disabled
    until the operator field is filled per Q2 (operator-name
    gate, mirrors CLI's `_validate_tenant_args` exit-2
    condition).
  - Nested `--details.<path>` filter rows: `QLineEdit` for the
    dotted path + `QLineEdit` for the value + remove button.
    Multi-row "+ Add details filter" pattern. Editing a row
    silently drops the active saved-query attribution back to
    ad-hoc so the meta-audit doesn't claim a mutated query is
    the canonical saved one.
  - CSV export `QPushButton` (mirrors `--format csv --out
    <path>`). File dialog for the destination; bypassed in
    tests via the `export_csv_to(path)` headless hook.
- New audit-dashboard wrapper service:
  `terranova_operator/services/audit_dashboard.py` (~270 LOC).
  Thin layer over `tnv.audit_dashboard.{query, saved_queries,
  walker, outputs.csv}` so the panel never imports CLI argparse
  internals. Emits `audit_dashboard.query_run` event #38 with
  `actor=terranova_operator.audit_dashboard` and
  `output_format='gui'` on every panel-driven query (parity with
  CLI PR δ #116).
- `terranova_operator/models/audit_model.py` — extended with a
  Site column (index 6) reading the top-level `event.site_id`
  per Q3 (always-visible Site column); cross-tenant queries get
  the dimension they need, single-site queries leave it blank
  or repeat site_id.
- Auto-tail unchanged for single-site browsing; cross-tenant
  mode unconditionally clears the watcher (no single file for
  `QFileSystemWatcher` to track) and auto-toggles the auto-tail
  checkbox off so operators don't see a checked-but-no-op
  marker.
- Tests (40 new in this PR):
  - `tests/operator/test_audit_screen.py` extended with 24 new
    tests covering saved-query dropdown population + Q1 refresh
    semantics + filter-combo mirroring + Q2 cross-tenant +
    operator gate + auto-tail suspension + details-filter
    add/remove/collect/blank-skip + saved-query attribution
    drop + CSV export round-trip.
  - New `tests/operator/test_audit_dashboard_service.py` — 16
    service-layer tests (no Qt) covering happy-path queries,
    cross-tenant walker, validation gate, CSV round-trip, and
    meta-audit emit shape.
  - Drift-guard `test_service_covers_all_cli_subcommands` pins
    every public CLI subcommand (`query`, `run`,
    `list-queries`) to a service handler in
    `CLI_SUBCOMMAND_HANDLERS` so a future CLI feature can't
    silently bypass the GUI port.

Full test sweep: 2806 passed across `tests/` with no
regressions in audit-log invariants, audit-dashboard, or
operator suites.

### PR β — Customer-form schema extension ✅ SHIPPED 2026-06-14

**Closes the customer-wizard parity.** The existing
`customer_form.py` covered wizard sections §1 (Identity), §2
(Contacts), §3 (Portfolio), §7 (Delivery). PR β adds §4 (Technical
defaults), §5 (Economics defaults), §6 (Branding + report
preferences + severity_thresholds), §8 (Operations), §9
(Compliance & data), §10 (Notes), and the optional
[substation_defaults] block.

(Memo originally said "blocks 5-14" — that was sloppy paraphrasing
for "the rest of the schema." The wizard's intake form has 10
numbered sections + an optional substation block; PR β covers all
6 sections + the optional block that weren't already in the GUI.)

**Three PR-β-specific decisions resolved 2026-06-14 via
AskUserQuestion before code per [[feedback-ask-before-code]]:**

1. ✅ **Tab structure = one tab per wizard section.** Tab labels
   match the paper form's §-numbers so an operator transcribing
   post-call navigates by section. Final structure: 11 form tabs +
   Activity = 12.
2. ✅ **NERC CIP gate = always visible with `leave blank if not
   applicable` hint.** Mirrors CLI wizard's "skip if blank"
   behavior; the new `ValidationHintWidget` explains the policy
   inline so operators understand what a blank value means.
3. ✅ **Section 10 notes widget = `QTextEdit` (multi-line, 72px
   tall).** Operators paste paragraph-shaped call-notes here;
   single-line truncation would lose context.

**As shipped:**

- `terranova_operator/screens/customer_form.py` — 7 new tabs in
  wizard-section order: Technical (§4), Economics (§5),
  Branding & reports (§6, including the severity_thresholds
  `override_iec_defaults` toggle), Operations (§8), Compliance
  (§9), Notes (§10), Substation (optional block).
- New `terranova_operator/screens/_hint_widget.py`:
  `ValidationHintWidget` is a `QLabel` subclass that slots into a
  form layout, hides/shows on demand, tracks visibility intent
  independent of the dialog being shown (so unit tests pass
  without `dialog.show()`). PR γ reuses for the stewardship NAICS
  callout.
- `terranova_operator/services/customer_write.py` —
  `CustomerPayload` grew from 37 to 75 fields (all wizard sections
  represented 1:1 by field name); `_apply_payload` writes the new
  TOML blocks; `load_payload` reads them back with the wizard's
  documented defaults when sections are missing (so a pre-PR-β
  customer.toml loads cleanly into the extended GUI). New
  `_split_csv` / `_join_csv` helpers project array-typed wizard
  fields (`report_preferences.formats`,
  `report_preferences.custom_sections`,
  `compliance.additional_standards`) so GUI-saved + CLI-wizard-
  written files have byte-shape parity at the TOML level.
  `_CUSTOMER_AUDIT_PATHS` extended so the `customer.edited` event
  emits `fields_changed` deltas for every new field.
- Substation defaults conditional block: blank skips the
  `[substation_defaults]` TOML block at save; clearing a
  previously-set NERC CIP default removes the block (the file
  converges to the wizard's create-time shape).
- Tests:
  - 11 new tab-round-trip tests (Technical, Economics,
    Branding & reports + TOML-array shape pin + severity_thresholds
    placement pin, Operations, Compliance + array-shape pin, Notes
    multi-line round-trip).
  - 4 substation tests (blank-skips-block + set-writes-block +
    clearing-removes-block + always-visible-hint).
  - 4 ValidationHintWidget unit tests (hidden-when-empty,
    visible-when-initial, show-then-clear, blank-text-clears).
  - 1 drift-guard `test_customer_form_field_parity` that pins
    every key in `tnv.wizard.customer_defaults.PROMPT_CONTEXT` to
    a field on `CustomerPayload` so a wizard schema change can't
    silently outrun the GUI port.
  - 1 backwards-compat test pinning that a legacy customer.toml
    (only sections 1, 2, 3, 7) loads cleanly with wizard defaults
    for the new sections.
  - Existing `test_edit_path_preserves_unknown_sections` updated:
    the fixture sections (`[technical_defaults]`, `[notes]`) are
    now form-managed; the test now exercises a fully out-of-schema
    `[custom_review]` block to validate the survive-unknown
    contract on actually-unknown sections.

Full test sweep: 2826 passed across `tests/` with no regressions in
customer-wizard, audit-log, audit-dashboard, or any other surface.

### PR γ — Stewardship NAICS callout in GUI ✅ SHIPPED 2026-06-14

**Closes the stewardship-mode enforcement parity.** Mirrors the
CLI customer wizard's NAICS-prompt callout and centralises the
text on both surfaces.

**As shipped (~200 LOC + tests):**

- `tnv/_stewardship.py` — new `STEWARDSHIP_CALLOUT_TEXT`
  constant carrying the canonical advisory text
  ("Note: methane / agriculture inspection workflows are in
  stewardship mode per ADR-0025 — pipelines work but aren't
  actively advancing. See docs/operator/stewardship-mode.md.").
  Single source of truth for both surfaces.
- `tnv/wizard/customer.py` — refactored the inline string at the
  NAICS prompt to print `STEWARDSHIP_CALLOUT_TEXT`. CLI output
  shape unchanged (the 2-space indent is preserved by the
  formatting); the substring assertions in
  `test_wizard_naics_prompt_shows_stewardship_callout_*` continue
  to pass.
- `terranova_operator/screens/customer_form.py` —
  `_build_identity_tab` adds `_naics_stewardship_hint`
  (`ValidationHintWidget` reused from PR β) directly beneath the
  NAICS edit; the field's `textChanged` signal calls
  `_on_naics_changed` → `_sync_naics_stewardship_hint` which
  shows / hides the hint based on
  `tnv._stewardship.is_stewardship_naics`. Idempotent + cheap.
  An edit-mode load with a stewardship NAICS surfaces the hint
  automatically because `_populate` calls
  `self._naics.setText(payload.naics)` which fires the same
  textChanged signal.
- Click-through link: **not implemented in v1.** The original
  open question 4 in this memo recommended shell-out to the
  system markdown handler; the text reference
  `"See docs/operator/stewardship-mode.md."` is already in the
  hint string. Keeping v1 plain-text matches the CLI (which is
  also plain-text). A click-through is a separate ergonomics
  improvement once an operator asks for it.

**Tests (14 new):**

- Default solar NAICS (221114) + blank NAICS → hint hidden.
- Parametrized positive matrix: each
  `STEWARDSHIP_NAICS_PREFIXES` entry (211110, 213111, 111110,
  112511) triggers the hint.
- Parametrized negative matrix: 221114, 221122, 237130, 541330
  do not trigger.
- Hint clears when operator corrects a stewardship code.
- Edit-mode load with stewardship NAICS surfaces the hint
  without retype.
- Drift-guard `test_gui_naics_hint_uses_canonical_text` pins the
  GUI hint text to `STEWARDSHIP_CALLOUT_TEXT` verbatim.
- Drift-guard `test_cli_wizard_uses_canonical_callout_text`
  runs the wizard end-to-end with a stewardship NAICS and
  asserts the constant appears verbatim in stdout.

Full test sweep: 2840 passed (45 customer-form tests, including
the 14 new PR γ tests). No regressions in customer-wizard,
stewardship, audit-log, audit-dashboard, or any other surface.

## Open scope questions — decide before each PR lands

For PR α (✅ resolved at PR-open 2026-06-14, shipped in PR #141):

1. ✅ **Saved-queries dropdown UX = on-every-open.** Resolved
   via AskUserQuestion at PR-open; reload `config/audit_queries.toml`
   on every panel refresh. Implementation in
   `AuditScreen._rebuild_saved_query_picker`; pinned by
   `test_saved_query_dropdown_repopulates_on_refresh`.

2. ✅ **Cross-tenant gate = operator-name input required.**
   Resolved via AskUserQuestion at PR-open; refresh button
   stays disabled until the operator-name field is non-empty.
   Mirrors CLI's `_validate_tenant_args` exit-2 condition.
   Implementation in `AuditScreen._sync_refresh_button_enabled`;
   pinned by
   `test_cross_tenant_disables_refresh_button_until_operator_filled`.

Bonus PR α question (not in the original memo but surfaced
during implementation): how should the table represent the
per-event site under cross-tenant queries?

3. ✅ **Site column = always visible (7th column).** Resolved
   via AskUserQuestion at PR-open; added a Site column at index
   6 on `AuditTableModel` reading top-level `event.site_id`.
   Cross-tenant queries get the dimension they need; single-site
   queries leave it blank or repeat the site_id (cheap context);
   existing tests stayed green because the first 6 column
   indices were unchanged.

For PR β (✅ resolved at PR-open 2026-06-14, shipped):

3. ✅ **NERC CIP default visibility = always visible with hint.**
   Resolved via AskUserQuestion; the field always appears on the
   Substation tab with a `ValidationHintWidget` explaining "leave
   blank if not applicable." Blank skips the `[substation_defaults]`
   TOML block at save (mirrors CLI wizard). Implementation in
   `customer_form.py::_build_substation_tab`; pinned by
   `test_substation_nerc_cip_blank_skips_toml_block` +
   `test_substation_nerc_cip_set_writes_toml_block` +
   `test_substation_clearing_nerc_cip_removes_block`.

Additional PR β questions resolved at PR-open (not in original
memo but surfaced during scoping):

4. ✅ **Tab structure = one tab per wizard section** (Identity /
   Contacts / Portfolio / Technical / Economics / Branding & reports
   / Delivery / Operations / Compliance / Notes / Substation +
   Activity = 12 tabs). Matches paper-form §-numbers; operator
   navigates by section number.

5. ✅ **Section 10 notes widget = QTextEdit (multi-line, 72px tall).**
   Operators paste paragraph-shaped call notes; single-line
   truncation loses context.

For PR γ (✅ resolved at PR-open 2026-06-14, shipped):

6. ✅ **Click-through link mechanism = deferred (no link in v1).**
   The CLI customer wizard's NAICS callout is also plain-text;
   the GUI matches that for surface parity. The path reference
   `docs/operator/stewardship-mode.md` is already in the hint
   string. A click-through is a separate ergonomics ask once an
   operator wants it — opening here would have been
   single-source-of-truth churn (would need a new `tnv._stewardship`
   API for the path; would need a per-OS shell-out wrapper) for
   marginal v1 value.

## Arc complete

All three PRs shipped 2026-06-14:

- **PR α** (#141) — audit-dashboard Qt panel parity. Saved
  queries dropdown, cross-tenant + operator-name gate, nested
  `--details.<path>` filter rows, CSV export, meta-audit event
  #38 emit from GUI. Parity drift-guard pins every CLI
  subcommand to a service handler.
- **PR β** (#142) — customer-form schema extension. Form grew
  from 4 active tabs to 11 + Activity; `CustomerPayload` grew
  37 → 75 fields; all 10 wizard sections + the optional
  `[substation_defaults]` block. `ValidationHintWidget` pattern
  introduced for the substation NERC CIP "leave blank if not
  applicable" explainer.
- **PR γ** (this PR) — stewardship NAICS callout. Reuses
  `ValidationHintWidget` for the NAICS field's stewardship
  advisory. `STEWARDSHIP_CALLOUT_TEXT` hoisted to
  `tnv._stewardship` as single source of truth for both CLI
  customer wizard + GUI customer form.

The CLI customer wizard's NAICS callout + the GUI customer form's
NAICS callout are now pinned to the same constant — a future
wording edit propagates to both surfaces automatically.

## Total effort — final

3 PRs × ~1 session each, all shipped 2026-06-14 in a single
focused session (the arc landed end-to-end without context-switch).
Actuals:

- PR α: 1445 LOC (audit-dashboard parity + 40 new tests).
- PR β: 1518 LOC (customer-form schema parity + 20 new tests).
- PR γ: ~200 LOC (NAICS callout wiring + 14 new tests +
  CLI refactor + canonical constant hoist).

Total surface ~3100 LOC across the arc, ~2× the original
~1100-1400 estimate. Overage came from PR α's drift-guard test
coverage (the test file ended up almost as large as the code) +
PR β's complete-schema port (the original "extend to blocks
5-14" memo language understated the work — actually 6 new
sections + 1 optional block, with 42 new payload fields). PR γ
landed inside the original estimate because PR β had already
established the `ValidationHintWidget` pattern.

## Related work / references

- **`docs/scoping/audit-dashboard-arc-2026-06-07.md`** — the
  CLI arc this PR α is the Qt follow-up for. The memo's "Qt
  operator-panel wrapping is a separate future arc" note is
  the explicit precedent.
- **`docs/scoping/operator-wizard-customer-arc-2026-06-08.md`**
  — the CLI customer-wizard arc PR β is the GUI parity for.
- **`docs/scoping/stewardship-mode-arc-2026-06-08.md`** —
  PR γ ports its customer-wizard NAICS callout pattern.
- **`docs/scoping/three-perspective-evaluation-2026-06-13.md`**
  — the eval memo's Move B (customer-summary rollup view) is
  adjacent to PR α; this arc takes priority because the
  parity gap is concrete + the eval's Move B is a forward
  feature not parity work.
- **`terranova_operator/screens/audit.py`**,
  **`customer_form.py`** — the two GUI screens that grow.
- **`tnv/_stewardship.py`** — the single source of truth PR γ
  pulls from.
- **[[feedback-ask-before-code]]** — all three arc-level
  decisions resolved before code.
- **[[feedback-small-bite-prs]]** — all three PRs inside the
  sweet spot.
- **[[feedback-update-memo-reflex]]** — this memo becomes the
  canonical record of the parity arc until each PR's "As
  shipped" section captures the deltas.
