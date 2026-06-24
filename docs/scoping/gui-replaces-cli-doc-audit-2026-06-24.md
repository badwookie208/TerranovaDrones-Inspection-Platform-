# GUI-replaces-CLI doc audit — 2026-06-24

**Driver:** Strategic-direction memo priority 2 — "No documentation
that says `python -m tnv ...` in operator-facing surfaces (operator
README, daily-workflow, wizard family docs, error messages shown in
the GUI). The CLI form remains in developer/integrator docs only." See
[`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md).

**Surfaced by:** the 2026-06-24 operator-GUI newcomer assessment
([`operator-gui-newcomer-assessment-2026-06-24.md`](operator-gui-newcomer-assessment-2026-06-24.md))
flagged this as sev 1 — 98 `python -m tnv X` references across 10
operator docs directly violate the priority. That assessment closed
4 sev-2 string fixes (#177) and **deliberately queued this larger
sweep separately** so the polish bundle stayed bite-sized.

**Scope at a glance:**

| Doc | Refs | Lines | Notes |
| --- | --: | --: | --- |
| `daily-workflow.md` | 25 | 289 | Canonical entry-point doc the README points new hires at. Worst offender; biggest restructure. |
| `migration.md` | 14 | 81 | **EXEMPTED from sweep** — the four-surface map; refs are load-bearing |
| `wizard-family.md` | 12 | 240 | Rollup doc with decision table; sweep + restructure |
| `audit-dashboard.md` | 10 | 252 | Operator JSONL audit-log query primer |
| `customer-onboarding.md` | 9 | 515 | Customer-intake walkthrough; largest doc |
| `site-bootstrap.md` | 9 | 329 | Solar-site scaffolding |
| `substation-bootstrap.md` | 8 | 479 | Substation scaffolding |
| `stewardship-mode.md` | 6 | 283 | ADR-0025 posture + reactivation |
| `how-to-run.md` | 3 | 605 | Already mostly GUI-shaped per #144; small targeted edits |
| `field-reference.md` | 2 | 117 | Mostly clean per #145; small targeted edits |
| **Total in-scope** | **84** | — | (98 − 14 exempted) |

---

## Load-bearing decisions (locked 2026-06-24)

### D1 — Replacement form: hybrid GUI-primary + collapsed Power-user CLI sidebar

Each workflow doc leads with the **GUI walkthrough** ("In the operator
GUI, click **Customers → New customer…**"). A subordinate
`<details><summary>Power-user CLI</summary>` block at the end of each
section shows the shim form (`tnv X`) for scripted / headless cases.
Matches strategic-direction priority 2's "CLI may exist as a secondary
path but the GUI is what gets sales-demo'd, trained on, and used."

**Why hybrid (not GUI-only with CLI in `docs/dev/`):**
- The scripted-run use case is real (CI, audit-dashboard automation,
  bulk operations) — operators have written workflows around the CLI;
  removing it from operator docs entirely would silently break them.
- Collapsed `<details>` keeps the GUI walkthrough visually primary
  (the default-expanded view is GUI-only) while leaving the CLI
  discoverable for the rare scripted case.
- Avoids a new `docs/dev/` directory + duplication of workflow context
  between operator and dev forms.

**Why not just shim-form-inline (`python -m tnv X` → `tnv X` only):**
- Doesn't address the structural issue. A no-code hire still sees a
  code block as the primary path. Priority 2's bar is "GUI-first," not
  "less-ugly-CLI-form."

**Replacement form for the CLI block itself:** `tnv X` (the
`bin/tnv.cmd` shim form from #144) — NOT `python -m tnv X`. Matches
the README's preferred form and what `--help` advertises.

### D2 — `migration.md` exempted from the sweep

`migration.md` is the **four-surface map** (Qt GUI / `bin/tnv.cmd`
launcher / per-module CLI / legacy PS1) explicitly documenting all
forms. Its 14 `python -m tnv X` references are load-bearing — they
document the "per-module CLI" column in the surface table. Operators
debugging cross-surface (e.g. "which form did this audit event come
from?") need this reference.

**Drift-guard skips migration.md** by name. Adding a new operator
doc that legitimately needs `python -m tnv X` references requires
updating the drift-guard's exemption list with a rationale comment.

### D3 — Drift-guard pinning the convention

New test `tests/test_operator_docs_gui_first.py`:

1. Walks every `docs/operator/*.md` (except `migration.md`).
2. Fails if any contain `python -m tnv X` references **outside a
   `<details><summary>Power-user CLI</summary>`** block — the regex
   needs to be context-aware enough to allow the sidebar pattern but
   reject naked `python -m tnv X` in the GUI-primary body.
3. Counts the docs swept and asserts ≥ 9 (current count of
   non-exempt operator docs); this fails-loud if a doc gets renamed
   or moved without the drift-guard being updated.

Implementation note: the existing drift-guard suite at
`tests/test_daily_workflow_docs.py` (35 tests) pins specific GUI
panel names — keep those; this new test is a separate file pinning
the form convention across the whole `docs/operator/` directory.

### D4 — `README.md` already clean

The repo-root README was rewritten in #144 to use `bin/tnv.cmd <X>`
form throughout; **no `python -m tnv` references** (verified
2026-06-24 via grep). README is not part of this arc.

---

## Arc decomposition (per [[feedback-small-bite-prs]])

This arc lands as a **multi-PR sequence** (~300-450 LOC sweet spot
per PR) rather than one mega-sweep. Each PR is independently
mergeable, has its own drift-guard updates, and matches the
"first-doc-as-template, subsequent-docs-follow-pattern" cadence the
prior assessment cycles used.

### PR α (this PR) — the scoping memo

**What lands:** this memo + the drift-guard skeleton (passing).
**Does NOT sweep any operator docs yet** — that's PR β. Landing the
scoping memo first commits the structural decisions before any docs
move. The drift-guard ships in skeleton form (counts docs, asserts ≥
9 non-exempt operator docs exist) so PR β can switch on the
form-convention assertion when the first doc lands.

**Diff size:** ~250 LOC (this memo + test skeleton). docs-only.

### PR β — `daily-workflow.md` rewrite (the template)

**Why first:** it's the entry-point doc the README points new hires
at, the worst offender (25 refs), and the structural template the
other sweeps will copy. Establishing the GUI-primary + sidebar
pattern here makes subsequent sweeps mechanical.

**What lands:**
- Phase table reordered: GUI column first, CLI column second (drops
  the per-module column entirely — that's migration.md's job).
- Each phase below the table opens with the GUI walkthrough
  ("Phase 1 — Onboard the customer. In the operator GUI, click…");
  CLI block moves to a collapsed `<details>` sidebar.
- The `git mv customers/<slug> ...` reference removed (no-code hire
  can't use git); replace with "use the Customers screen's Delete
  button — it archives safely."
- The `TERRANOVA_API_TOKEN` reference moves into a "If you need the
  SaaS API audit log specifically" sidebar with a clear "this is
  power-user / scripted only" caveat (the env-var requirement is
  acceptable for power users, not for the operator's daily flow).
- Drift-guard switched ON for `daily-workflow.md`.

**Diff size:** ~300-400 LOC including test updates. Probably the
biggest PR in the arc; the rest are mechanical copies of this
template.

### PR γ — workflow docs sweep (5 docs)

**What lands:** apply the PR β template to:
- `wizard-family.md` (12 refs)
- `customer-onboarding.md` (9 refs)
- `site-bootstrap.md` (9 refs)
- `substation-bootstrap.md` (8 refs)
- `stewardship-mode.md` (6 refs)

44 references swept. Each doc opens with GUI walkthrough; CLI moves
to sidebar. Drift-guard pins all 5.

**Diff size:** ~400-500 LOC; if it tips over the sweet spot, split
into γ.1 (wizard-family + customer-onboarding + stewardship-mode)
and γ.2 (site-bootstrap + substation-bootstrap).

### PR δ — `audit-dashboard.md` + remainder

**What lands:**
- `audit-dashboard.md` (10 refs) — has special structure (CLI-flag
  reference table); the sidebar pattern needs to accommodate flag
  documentation. May need a custom subsection in the doc rather than
  just `<details>` wrappers.
- `how-to-run.md` (3 refs) + `field-reference.md` (2 refs) — small
  targeted sweeps.
- Drift-guard pins all remaining docs; ≥9 assertion becomes "all
  non-exempt docs swept" check.

**Diff size:** ~200-300 LOC.

---

## What this arc does NOT do

- **Does NOT rewrite `migration.md`** (D2 exemption).
- **Does NOT touch the customer-facing SaaS frontend docs** (already
  non-technical-audience-shaped per #148/#149/#156).
- **Does NOT modify `tnv/` CLI behavior** — `python -m tnv X` keeps
  working; only docs change. CLI argparse `prog=` already uses the
  shim form when invoked via the launcher (per #145's
  `TNV_CLI_PROG` threading).
- **Does NOT delete the CLI surface.** Operators with scripted
  workflows still get the CLI form, just in the `<details>` sidebar.
- **Does NOT add a new `docs/dev/` directory.** Operator-facing docs
  carry the CLI in subordinate sidebars; no separate dev-docs
  surface.

---

## Cross-references

- [`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md) — the priority driving this arc.
- [`operator-gui-newcomer-assessment-2026-06-24.md`](operator-gui-newcomer-assessment-2026-06-24.md) — the assessment that surfaced this work as load-bearing.
- [`../operator/migration.md`](../operator/migration.md) — the exempted four-surface map.
- ADR-0025 (stewardship-mode pivot — extended by strategic-direction memo).

## Open questions (resolved during scoping)

| # | Question | Resolution | Where |
| - | --- | --- | --- |
| Q1 | Replacement form? | Hybrid GUI-primary + collapsed `<details>` Power-user CLI sidebar | D1 |
| Q2 | Should `migration.md` be swept? | No — it's the four-surface map; exempted by name | D2 |
| Q3 | New `docs/dev/` directory? | No — CLI lives inline in operator docs as sidebar | D1 |
| Q4 | Replace `python -m tnv X` with what form? | `tnv X` (shim form from #144) | D1 |
| Q5 | One mega-sweep or per-doc PRs? | Per-doc sequence: α (this memo) → β (daily-workflow.md template) → γ (5 workflow docs) → δ (audit-dashboard + remainder) | Arc decomposition |
