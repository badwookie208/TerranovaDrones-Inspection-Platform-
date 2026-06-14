# Three-perspective evaluation — 2026-06-13

**Status:** open. Memo-only artifact; surfaces 2-3 candidate
moves for the next session ranked by customer-value / scope.
Decision on which move to pick happens out-of-band with the
platform owner via AskUserQuestion per [[feedback-ask-before-code]].
**Date:** 2026-06-13.
**Driver:** First formal three-perspective evaluation memo.
The prior 2026-06-05 evaluation was conversational + surfaced
six unscoped items (PRs #101-#105 + the still-blocked SDK-shim
ε'). With the operator-wizard family + audit-dashboard +
stewardship-mode arc cluster all closed, plus a clean
dependabot sweep, this is the first quiet roadmap moment in
~3 weeks. A fresh evaluation re-baselines the strategic
direction before any new arc commits.

## Honest scope statement — read first

**Memo-only PR; no code.** Single file under
`docs/scoping/three-perspective-evaluation-2026-06-13.md`. Per
the 2026-06-09 handoff doc (prompt 2), this is intentionally a
"checkpoint" artifact: it sets up the next session's pick, it
doesn't commit to one.

The **load-bearing structural choice** is that the eval is
written *before* the platform owner picks a move, not after.
The three candidate moves below carry honest three-perspective
scoring; the owner picks; the next session scopes the chosen
move as its own arc memo if it warrants one.

## What shipped since 2026-06-05

### Arc-level deliverables (8 arcs / 17 PRs)

| Arc | PRs | Customer-facing value |
|---|---|---|
| **Audit-log dashboard** | #112-#116 (memo + α + β + γ + δ) | Cross-site walker for compliance reviews; saved-query TOML; nested `--details.<path>` filters; meta-audit (`audit_dashboard.query_run` event #38). |
| **Site-bootstrap wizard** (solar PV) | #117-#119 (memo + α + β) | Cross-platform `python -m tnv.wizard site` interactive scaffolder + Windows/Linux parity (replaces `bin/tnv-new-site.ps1`); per-aircraft defaults; canonical site.toml with `[detect]` block. |
| **Substation site-wizard** | #120-#122 (memo + α + β) | Cross-platform `python -m tnv.wizard substation` scaffolder with 10 blocks + per-modality dispatch + NERC CIP safety prompt via `ask_exact()`. |
| **Customer-onboarding wizard** | #123-#125 (memo + α + β) | `python -m tnv.wizard customer` + 14 blocks + transcript-record dual-write + two-step slug confirm + refuse-to-overwrite. Closes the wizard family. |
| **Wizard-family rollup** | #126 | Discoverability landing page (`docs/operator/wizard-family.md`) indexing all four wizards with decision table + cascade diagram. |
| **SDK-shim ε' rig-independent half** | #128 + #127 (status memo) | `tnv.detect` IEC validity gate fires when SDK absent on R-JPEG runs — closes audit-trail gap without the rig dependency. |
| **Stewardship-mode enforcement** | #130-#134 (memo + α + β + close-out) | Six-layer guardrail against drift on the ADR-0025 strategic-focus pivot: runtime emit (event #39) + pytest marker + NAICS callout + operator-docs landing page + model-card annotations + the strategic ADR itself. |
| **Operator-wizard arc memo refresh** | #129 | Stale-header hygiene. |

### Hygiene / maintenance

- **Dependabot backlog cleared** (#1, #2, #3, #4, #5, #6, #7,
  #54). Node 24 runner-deprecation prep (#1 + #2) landed with
  3 days margin before the 2026-06-16 cutoff. PR #54
  (`actions/setup-node 4→6`) confirmed the Qt resource-leak
  intermittent flake on the operator shard is real but
  transient — single-retry strategy works.

### In flight

- **PR #135** — wizard bare-call interactive picker. CI green
  across all 4 shards; approved + open; awaiting merge.

### Total shipped

- **17 production PRs + 8 dependabot PRs + 1 in flight = 26 PRs**
  across 8 days (2026-06-05 → 2026-06-13).
- **Roughly +6,000 LOC + tests; ~500 new tests** across the
  cluster.

### What did NOT ship

- **SDK-shim ε' rig-dependent half** — blocked on external
  blackbody rig procurement. Status confirmed at #127
  (2026-06-08): "ordered / sourcing in progress, timeline
  open-ended." No movement signaled in this checkpoint.
- **SDK-shim δ' (FLIR Atlas fallback)** — conditional; ships
  only if a customer fleet surfaces a `flirpy` parse error.
  No signal yet.

## Three-perspective frame

For each candidate move below, three perspectives:

- **Customer value** — what changes for the operator / customer
  / sales conversation if this ships.
- **Engineering quality** — code-health signal: closes a real
  gap (vs adds surface area), test discipline, drift-guard
  fit.
- **Strategic posture** — alignment with ADR-0025
  (solar + substation in-focus, methane + agriculture
  stewardship mode) + the platform's "audit-trail first"
  mindset.

## Candidate moves

### Move A — Daily-workflow rollup + `tnv` top-level launcher

**Customer value:** The platform's operator surface is now
4 wizards (`tnv.wizard {preflight, customer, site, substation}`)
+ audit-dashboard CLI + per-domain pipeline CLIs
(`tnv.{solar, substation, methane, agriculture}`) + report +
portal renderers. That's ~10 entry points. No "today's flight"
sequence doc walks an operator from sales-handoff to delivery
in one path. The bare-call picker (PR #135 in flight) is a
small step inside one CLI; a unified `python -m tnv` top-level
+ a `docs/operator/daily-workflow.md` walkthrough is the next
step. **Operator productivity + first-time-onboarding clarity.**

**Engineering quality:** Modest surface. New `tnv/__main__.py`
shim that dispatches to subpackages + a 200-line docs
walkthrough + drift-guards. No new audit events; existing
events suffice. Risk: tight coupling between the top-level
launcher and the per-subpackage CLIs. Mitigation: thin
delegation, no business logic at the top level.

**Strategic posture:** Pure UX polish on the in-focus
solar + substation surface. Doesn't touch stewardship modes.
ADR-0025-aligned.

**Estimated scope:** 1 arc, 2 PRs, ~250-400 LOC + tests.
Sweet-spot per [[feedback-small-bite-prs]].

### Move B — Customer-level audit-dashboard rollup view

**Customer value:** The audit-dashboard CLI (`tnv.wizard.audit_dashboard`)
operates per-tenant + per-event-type today. A customer dashboard
view ("here are all your sites + their last-wizard runs + last
inspection + open anomalies above P0/P1") doesn't exist. The
audit-trail data is all there — the query surface just doesn't
roll it up to customer-level summary. **Compliance + customer-
relationship management value.** Single command an operator
runs before a customer call to get the current state.

**Engineering quality:** Real surface — a new
`tnv.wizard.audit_dashboard customer-summary <slug>` subcommand
that does cross-site aggregation. Test-heavy: site enumeration,
event-type rollup, anomaly join, output formatting. Drift-guard
fit: the rollup pulls from the existing audit-dashboard primitives.
Risk: the rollup is the first "join across sites" surface in the
audit-dashboard; could leak tenant-isolation if not careful.
Mitigation: enforce the `--tenant <slug>` gate at the rollup
boundary (no `--cross-tenant` for customer-summary).

**Strategic posture:** Strengthens the audit-trail-first
mindset. Doesn't touch stewardship modes. ADR-0025-aligned.

**Estimated scope:** 1 arc, 2 PRs (α: rollup core +
`customer-summary` subcommand; β: docs walkthrough).
~400-500 LOC + tests. Inside the sweet spot.

### Move C — Customer-portal preview / iterate loop

**Customer value:** Today the customer portal HTML is rendered
as part of `tnv.report.generate` — same renderer pass produces
the operator PDF + the offline portal HTML. There's no
preview-without-PDF path. An operator who wants to iterate on
portal styling, customer-facing wording, or anomaly grouping
has to wait for the full PDF round-trip (Edge headless + 30s
typical). A `python -m tnv.customer_portal render <site_dir>`
standalone command + a watch/auto-refresh flag would close
that gap. **Operator iteration productivity + sales-
conversation polish on the customer-visible deliverable.**

**Engineering quality:** Refactor risk — currently the portal
renderer reuses HTML fragments from the report renderer. A
standalone path requires extracting those fragments cleanly,
or accepting some duplication. Mitigation: start with the
duplication path; refactor in PR β if it clearly helps.

**Strategic posture:** In-focus surface (solar + substation
both use the customer portal). Doesn't touch stewardship modes.
ADR-0025-aligned.

**Estimated scope:** 1 arc, 2 PRs (α: standalone renderer
command + auto-refresh; β: docs walkthrough + style-iteration
patterns). ~300-450 LOC + tests. Inside the sweet spot.

## Ranking — customer-value / scope ratio

1. **Move A (daily-workflow + top-level launcher)** —
   highest CV/scope. Smallest concrete improvement an operator
   first onboarding to the platform notices: one entry point,
   one docs walkthrough, end-to-end flow visible. Mechanical
   to ship after the wizard family + rollup landing page
   already established the discoverability pattern. The bare-
   call picker (#135) is a small first piece; the rest of this
   move is the natural extension.
2. **Move C (customer-portal preview)** — second on CV/scope.
   Visible to operators iterating on the customer-facing
   deliverable; meaningful operator-productivity unlock. Slight
   engineering risk on the renderer refactor; manageable.
3. **Move B (customer-summary rollup)** — third on CV/scope.
   Real value but more compliance-and-internal than direct
   customer-facing. Larger surface to test. Right after Move A
   or C if the audit-trail first mindset surfaces as the next
   priority.

## Gaps NOT proposed as next moves (and why)

- **SDK-shim ε' rig-dependent half** — externally blocked. Not
  actionable until rig procurement clears. Re-evaluate at next
  checkpoint.
- **SDK-shim δ' (FLIR Atlas fallback)** — conditional; no
  customer fleet signal yet. Don't pre-build.
- **YoY trending onboarding artifact (new-customer empty
  state)** — interesting customer-value angle but the surface
  is small. Would fold into Move C if Move C ships first.
- **Per-tenant DPA flows** (Cand 6 from ADR-0025 §"Forward
  work") — meaningful but bigger scope (legal review;
  per-tenant data lifecycle). Better as its own arc memo,
  not a checkpoint pick.
- **Methane / agriculture work of any kind** — refused per
  ADR-0025 + the now-shipped six-layer stewardship
  enforcement.

## Recommended starting move

**Move A** is the recommended starting move:

- Smallest concrete unlock for the most-visible operator
  surface.
- The bare-call picker work (#135) already established a
  small precedent for the pattern.
- Inside the [[feedback-small-bite-prs]] sweet spot.
- Mechanical scope; low risk of surprise.
- Lands cleanly without an external blocker.

If the platform owner prefers a different ranking, the eval
above carries the honest CV/scope frame for either Move C or
Move B as alternatives — both ship-able in roughly the same
session count.

## Total estimated effort

Each candidate move: 1 arc, 2 PRs, ~2 focused sessions. All
three inside the [[feedback-small-bite-prs]] sweet spot. No
external dependencies on any of A / B / C — the platform owner
can pick any of the three and the next session can execute
without further blocker.

## Related work / references

- **2026-06-05 conversational eval** — surfaced PRs #101-#105
  + SDK-shim ε'. All five customer-value items shipped; ε'
  still blocked. **Project memory (`MEMORY.md`)** records the
  state.
- **2026-06-09 handoff doc** (`docs/handoff-prompts-2026-06-09.md`)
  — prompt 2 framed this checkpoint.
- **ADR-0025** — strategic-focus pivot the candidate moves
  align with.
- **All eight arc-level scoping memos** (`docs/scoping/`) —
  prior load-bearing decisions surveyed.
- **[[feedback-ask-before-code]]** — the platform owner picks
  the move before any code lands.
- **[[feedback-small-bite-prs]]** — every candidate inside the
  sweet spot.
- **[[feedback-update-memo-reflex]]** — this memo becomes
  canonical state record alongside the scoping memos until
  the chosen move's own arc memo lands.
