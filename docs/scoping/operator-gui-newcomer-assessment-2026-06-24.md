# Operator-GUI fresh-hire newcomer assessment — 2026-06-24

**Driver:** Strategic-direction memo priority 2 — "fresh-hire-with-no-
computer-experience can operate the platform" (see
[`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md)).

**Assessor profile:** drone-experienced + zero-coding-experience.
Knows what an SD card is, what IEC §6.2 means, can fly a M3T mission.
Does NOT know: what git is, what a CLI is, what a slug is, what
`python -m X` does, why a filesystem path leak would be confusing.

**Cycle number:** this is the **second** newcomer assessment on the
operator-GUI surface (the first was #147, Tier 1). This pass uses the
stricter user profile mandated by the strategic-direction memo. Per
the cycle pattern documented in `project-terranova-state.md`, lower
tiers (1 / 2) on the operator GUI have already been run; this cold
walk synthesizes README → daily-workflow.md → GUI launch order with
the stricter "no-code" lens.

**Method:** read entry-point docs cold, walk the GUI surface via code
inspection of every screen + status-bar surface, capture jargon /
debug-leak / strategic-direction-violation. Did NOT boot the GUI live
this pass — Tier 3 (pytest-qt probe) already ran at #157; this cycle
focuses on user-facing strings + first-impression surfaces.

---

## Findings, ranked

### Sev 1 — Strategic-direction violation (out of scope for this PR; queues the next item)

**(S1.1) `docs/operator/*.md` surfaces `python -m tnv X` as the
canonical operator form — 98 references across 10 docs.**

Strategic-direction memo priority 2 explicitly says: "No documentation
that says `python -m tnv ...` in operator-facing surfaces (operator
README, daily-workflow, wizard family docs, error messages shown in
the GUI). The CLI form remains in developer/integrator docs only."

`docs/operator/daily-workflow.md` is the entry-point doc the README
points new hires at. Its phase table (line 31-37) puts the CLI command
in column 1 and the GUI panel as a cross-reference in column 3. Every
phase below the table shows ONLY a PowerShell-flavored code block with
`python -m tnv ...`. A no-code hire reads the canonical workflow doc
and sees PowerShell commands as the primary path, despite the README
declaring "Desktop GUI is the default for the office operator."

**Fix scope:** large. This is the **"GUI-replaces-CLI doc audit"**
item already queued at position #3 in the strategic-direction queue.
**Do not bundle here.** Address as a dedicated PR (or arc) so this
assessment's polish bundle stays tight.

**Severity rationale:** sev 1 because it's a direct strategic-direction
violation. Demoted from "in scope" to "queue separately" because the
fix is large and overlaps with an already-named queue item.

---

### Sev 2 — In scope: GUI strings that leak developer vocabulary to a no-code operator

**(S2.1) Customers screen "Slug" column header + filter placeholder.**

`terranova_operator/models/customer_model.py:25` defines
`_HEADERS = ("Customer", "Slug", "Sites", "Portfolio MW", "Cadence",
"Onboarded")`. The "Slug" column displays the URL-safe identifier (e.g.
`acme-energy-holdings`). A no-code drone tech doesn't know what a
"slug" is — they'd guess it's a typo or a status field.

`terranova_operator/screens/customers.py:93` sets the filter
placeholder text: `"Filter by name or slug…"`. Same jargon, same lens.

**Proposed fix:** rename "Slug" → "Short ID" in the column header and
"Filter by name or short ID…" in the placeholder. The internal field
name in the data model stays `slug` (load-bearing across the
codebase); only the user-visible label changes.

**(S2.2) Customers screen status footer leaks the full filesystem
path.**

`terranova_operator/screens/customers.py:128-131`:
```python
self._status.setText(
    f"{len(customers)} customer{'s' if len(customers) != 1 else ''} loaded "
    f"from {self._repo_root}"
)
```

Renders as: `3 customers loaded from C:\Users\badwo\TerranovaDrones-
Inspection-Platform`. The path is debugging information for the
developer who's wondering "which copy of the platform is running"; the
operator doesn't need it. A no-code hire reads it and worries they're
in the wrong folder.

**Proposed fix:** drop the path. Status reads: `3 customers` (or
`No customers — click "New customer…" to add one` for the empty
state). The path stays available via the MainWindow status bar (or a
future Help → About dialog) when a developer needs it.

**(S2.3) MainWindow status bar shows `repo: <full path>` permanently.**

`terranova_operator/main_window.py:149`:
```python
status.addWidget(QLabel(f"repo: {locate_repo_root()}"))
```

The status bar at the bottom of the main window permanently displays
the full filesystem path. "repo:" is the giveaway — a no-code hire
doesn't know what "repo" means. Even if they did, the path is fixed
per-laptop and never changes; surfacing it permanently wastes the
status-bar real estate.

**Proposed fix:** drop the `repo:` label from the always-on status
bar. Keep the version pill (`v0.X.Y`) — that's useful for support
calls. The repo path can move to a Help → About dialog or simply be
removed (operators don't need to know).

**(S2.4) Nav rail label "Audit" vs. customer SaaS frontend's "Audit
log".**

`terranova_operator/navigation.py:26`: `NavEntry("audit", "Audit")`.
The customer-facing Next.js frontend's sidebar (per #168 / #176)
labels the same concept "Audit log".

Inconsistency surfaces when a drone tech moves between products
(operator GUI for daily work, customer SaaS for compliance review).
Two labels for one concept invites the question "are these different
things?" — when they reference the same audit event stream.

**Proposed fix:** rename `NavEntry("audit", "Audit")` →
`NavEntry("audit", "Audit log")`. Internal `screen_id` stays
`"audit"` (load-bearing across tests + cross-screen routing).

---

### Sev 3 — Defer

- **(S3.1) `[Unassigned / Demo]` label** in the Sites screen's
  customer picker (`screens/sites.py:47`). Compound label is dense but
  not jargon. Hold for now.
- **(S3.2) "Sites && Inspections"** nav-rail label (`navigation.py:23`).
  Qt's `&&` escape renders as `&` so the user sees "Sites &
  Inspections" — fine. The compound label is dense though; could split
  into two nav entries (Sites / Inspections) in a future arc. Not
  newcomer-blocking.
- **(S3.3) `Filter by name or slug…` placeholder text styling** —
  ellipsis character (`…`) is fine, just calling out the unicode
  character in case some Windows shells render it oddly. Not seen in
  practice. Hold.

---

## Polish-bundle recommendation

Close (S2.1), (S2.2), (S2.3), (S2.4) in one bundled PR. All four are:
- User-visible strings only (no logic change)
- Small (each ~5-15 LOC) — bundle stays in [[feedback-small-bite-prs]]
  sweet spot (~150-250 LOC including test updates)
- Validated by existing pytest-qt + model tests that pin the headers,
  labels, and status-bar text — drift-guards become asserts for the
  new strings

Queue the **GUI-replaces-CLI doc audit** (S1.1 fix) as the next item;
it's a much larger surface (98 references across 10 docs) and
deserves its own scoping arc.

---

## What this assessment does NOT change

- ADR-0025 + strategic-direction memo's three priorities stand.
- The `slug` field stays in the data model (`tnv/`, `customers.toml`,
  customer dir naming, audit-event payloads) — only user-visible
  labels change.
- The customer SaaS frontend (`terranova/frontend/`) is out of scope
  here; #148 / #149 / #156 / #168 / #176 covered its newcomer-side
  passes.

## Cross-references

- [`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md) — the priorities driving this assessment.
- [`three-perspective-evaluation-2026-06-13.md`](three-perspective-evaluation-2026-06-13.md) — Tier 1 / 2 / 3 escalation framework.
- Newcomer-assessment cycle prior PRs: #144, #145, #146, #147, #148, #149, #156, #157, #158.
- ADR-0025 (stewardship-mode pivot — extended by strategic-direction memo).
