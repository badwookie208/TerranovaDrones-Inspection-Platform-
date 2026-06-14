# Operator-GUI parity arc — scoping memo

**Status:** open. Memo-only at this stage. 3 PRs proposed: PR α
(audit-dashboard Qt panel), PR β (customer-form schema
extension to 14 blocks), PR γ (stewardship NAICS callout).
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

### PR α — Audit-dashboard Qt panel parity (~500-700 LOC + tests)

**The biggest delta.** Three CLI features port natively to the
existing `audit.py` panel.

- `terranova_operator/screens/audit.py` — extended with:
  - Saved-queries dropdown populated from
    `tnv.audit_dashboard.queries.load_queries`.
  - Cross-tenant toggle (mirrors `--cross-tenant`) + operator
    name field (mirrors `--operator`).
  - Nested `--details.<path>` filter row: `QLineEdit` for the
    dotted path + `QLineEdit` for the value. Multi-row "add
    another filter" pattern matches the CLI's repeatable flag.
  - CSV export `QPushButton` (mirrors `--format csv --out
    <path>`). File dialog for the destination.
- New audit-dashboard wrapper service:
  `terranova_operator/services/audit_dashboard.py` (~150 LOC).
  Thin layer over `tnv.audit_dashboard.query.execute_query` +
  `tnv.audit_dashboard.csv_format.flatten` so the panel
  doesn't import CLI argparse internals. Emits
  `audit_dashboard.query_run` event #38 on every panel-driven
  query (parity with CLI PR δ #116).
- Auto-tail unchanged: `QFileSystemWatcher` continues to fire
  on single-site tail; cross-tenant + saved-query modes
  re-query on demand only (no auto-watch across 15+ sites).
- Tests:
  - `tests/operator/test_audit_screen.py` extended with
    saved-query dropdown population + nested filter row
    add/remove + cross-tenant toggle + CSV export round-trip.
  - New `tests/operator/test_audit_dashboard_service.py`:
    service layer unit tests (no Qt).
  - Drift-guard test that every public CLI subcommand
    (`query`, `run`, `list-queries`) has a corresponding panel
    handler — so a future CLI feature can't silently bypass
    the GUI port.

### PR β — Customer-form schema extension to 14 blocks (~400-500 LOC + tests)

**Closes the customer-wizard parity.** The existing
`customer_form.py` covers blocks 1-4 (identity, contacts,
portfolio, technical context). Blocks 5-14 are not in the
GUI today.

- `terranova_operator/screens/customer_form.py` extended with:
  - Block 5 — Service preferences (delivery channel, report
    formats).
  - Block 6 — Operations contacts (oncall, alerts).
  - Block 7 — Vendor relationships.
  - Block 8 — Insurance (COI, additional insured).
  - Block 9 — Compliance & data (IEC alignment, jurisdiction,
    retention; NERC CIP default surfaces if substation in
    portfolio).
  - Block 10 — Context & relationship notes (free-form;
    canonical paper form still primary for §10 sign-off).
  - Block 11-14 — Cascading defaults (substation defaults,
    economics defaults, technical defaults overrides).
- New validation-hint widget pattern: small reusable
  `ValidationHintWidget` class in
  `terranova_operator/screens/_hint_widget.py`. Inline message
  + tooltip; non-blocking; non-modal. PR γ reuses for NAICS
  callout.
- `terranova_operator/services/customer_write.py` extended to
  populate blocks 5-14 on write. Existing block 1-4 path stays
  unchanged.
- Tests:
  - `tests/operator/test_customer_form.py` extended with new
    block tabs populated round-trip.
  - Drift-guard test: every block in
    `tnv.wizard.customer.PROMPT_CONTEXT` has a corresponding
    GUI tab. Forces CLI/GUI schema parity to stay enforced.

### PR γ — Stewardship NAICS callout in GUI (~150-200 LOC + tests)

**Closes the stewardship-mode enforcement parity.** Mirrors PR
#132's CLI customer-wizard NAICS callout.

- `customer_form.py` block-1 NAICS edit — connect a
  `textChanged` signal that calls
  `tnv._stewardship.is_stewardship_naics` and surfaces a
  `ValidationHintWidget` (from PR β) below the NAICS edit if
  the typed code matches a stewardship prefix
  (`211`/`213`/`111`/`112`).
- Hint text mirrors the CLI exactly: "Note: methane /
  agriculture inspection workflows are in stewardship mode
  per ADR-0025 — pipelines work but aren't actively
  advancing. See `docs/operator/stewardship-mode.md`."
- Click-through link target: the operator-docs page
  (rendered via the GUI's existing markdown viewer if it
  exists; otherwise opens via system shell).
- Tests:
  - Hint fires on stewardship NAICS prefixes (positive
    matrix).
  - Hint stays hidden on non-stewardship codes (negative
    matrix incl. `221114` solar default).
  - Drift-guard: the hint text is loaded from
    `tnv._stewardship.STEWARDSHIP_CALLOUT_TEXT` (or a
    similar single source of truth) so CLI + GUI can't
    drift.

## Open scope questions — decide before each PR lands

For PR α:

1. **Saved-queries dropdown UX**: populate from disk on every
   panel open (always fresh) vs cache on first open (faster
   refresh). Recommend on-every-open — saved queries rarely
   change but freshness matters more than speed.

2. **Cross-tenant gate**: should the cross-tenant toggle be
   gated behind an operator-role check (the CLI's
   `--cross-tenant --operator <name>` requires explicit
   operator naming for the audit trail)? Recommend yes —
   surface a small operator-name input that's required when
   cross-tenant is toggled on.

For PR β:

3. **Block 9 NERC CIP default visibility**: only show the
   `[substation_defaults]` block when the customer's portfolio
   includes substation vertical, OR always show with "skip if
   not applicable" hint? CLI behavior is "skip if blank";
   recommend matching that — always show, conditionally
   populate.

For PR γ:

4. **Click-through link mechanism**: open
   `docs/operator/stewardship-mode.md` in the GUI's embedded
   viewer (if one exists) OR shell out to the system markdown
   handler? Recommend shell-out for consistency with how
   `audit-dashboard.md` is referenced from the audit screen
   today.

## Recommended starting move

**PR α** is the right starting move — it (a) closes the
biggest CLI/GUI delta, (b) establishes the
`audit_dashboard.py` service wrapper pattern PR β + PR γ can
follow if any of their work needs a service layer, and (c)
fires the new meta-audit events so the audit-trail loop
closes the moment the panel lands.

PR β is mechanical after PR α (10 new tab forms + the schema
extension + the validation-hint widget). PR γ is the smallest
(~150 LOC); ships standalone after PR β establishes the
widget pattern.

**Concrete shape for PR α**:

- Branch: `feat/terranova-operator-audit-panel`.
- File layout: edits to `terranova_operator/screens/audit.py`
  + new `terranova_operator/services/audit_dashboard.py` +
  edits to `tests/operator/test_audit_screen.py` + new
  `tests/operator/test_audit_dashboard_service.py`.
- Tests: ~30-40 in total.
- PR body: reference this memo + the audit-dashboard CLI
  features ported; cite the parity drift-guard test as the
  enforcement that prevents future drift.

## Total estimated effort

3 PRs × 1 session each = **~3 focused sessions**. PR α at
~500-700 LOC is at the upper end of [[feedback-small-bite-prs]]'s
sweet spot; PR β inside; PR γ well inside. Total surface
~1100-1400 LOC — comparable to the audit-dashboard arc's PR γ
+ PR δ combined.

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
