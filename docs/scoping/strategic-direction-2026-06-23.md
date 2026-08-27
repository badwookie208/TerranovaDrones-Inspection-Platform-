# Strategic direction — 2026-06-23

> **Extended by [`strategic-direction-2026-07-03.md`](strategic-direction-2026-07-03.md)** — adds Priority 4
> (field-technician ease-of-use, for the on-site phone app). The three
> priorities below still stand; read both memos.

**Status:** owner-set strategic direction. Drives every priority call
from now until superseded. **Read this BEFORE any other scoping memo.**
**Date:** 2026-06-23.
**Driver:** Founder-set direction during the 2026-06-23 session
(after the audit-arc + rate-limit + C9 + S1 + A4 work landed). Names
three priorities that should weight every queued item's value going
forward.

## The three priorities

### 1. Vertical focus — solar + substation only

Active investment is **solar + substation**. Everything else is
either stewardship-mode (maintenance only) per ADR-0025, or out of
scope entirely.

Tightening the ADR-0025 stewardship line: **methane + agriculture
get NO new investment — not even maintenance unless ADR-0025 is
superseded**. Bug fixes / dep bumps for methane/agriculture are still
in scope (per the original ADR-0025 language); active feature work,
new wizards, new analyzers, etc. are not.

Implication for prior arcs: previous polish work on methane +
agriculture pipelines (e.g. operator-wizard-arc + stewardship-mode-arc)
remains shipped but locked-in. Don't re-open those surfaces.

### 2. Operator UX bar — fresh-hire-with-no-computer-experience

**Anyone the company hires must be able to operate the platform.**
That includes someone whose first day involves opening a laptop for
the first time professionally.

Concretely:
- **GUI-first for every operator-facing workflow.** CLI surfaces
  (`tnv detect`, `tnv saas-audit`, etc.) are debug / power-user
  tools, not the primary path. New operator features default to the
  Qt operator GUI surface; the CLI may exist as a secondary path
  but the GUI is what gets sales-demo'd, trained on, and used.
- **No env vars in the operator's daily flow.** The operator must
  not be expected to set `TNV_*` / `TERRANOVA_*` env vars to do
  their job. Configuration goes through GUI dialogs that write to a
  config file the operator never sees.
- **No "open a terminal and run".** The operator's job ends at "click
  this button on the GUI" or "drag your SD card to this drop zone."
- **No documentation that says `python -m tnv ...`** in operator-
  facing surfaces (operator README, daily-workflow, wizard family
  docs, error messages shown in the GUI). The CLI form remains in
  developer/integrator docs only.
- **Errors must be readable** by someone who has never seen a stack
  trace. An error like "couldn't reach S3 — check network" is
  acceptable; a Python traceback in the GUI is not.

Implication for prior arcs: a lot of past polish work assumed an
operator comfortable with the CLI. The newcomer-assessment arcs
(#144-#149, #156-#158) did partial work toward this goal but never
established "no-computer-experience" as the explicit bar. Future
newcomer-assessment cycles should test against a synthetic user
profile of "drone-experienced + zero-coding-experience."

**This priority is operator-side specific.** The customer-facing
Next.js frontend (asset managers in `terranova/frontend/`) already
targets a non-technical audience by design; it should continue to.

### 3. Robust backend supporting all platform functions

The Tier-S pilot-readiness work (S1 backup, S2 audit logging, S3
rate limiting) closed the must-haves. **"Robust backend" is now a
permanent priority**, not a pre-pilot push.

Concretely this means:
- Every new feature surfaces on the backend FIRST with full multi-
  tenant isolation tests (#159 pattern) + audit-log integration
  (#166 emits automatically) + rate-limit coverage if it's an
  expensive endpoint.
- Operator-side and customer-frontend features that consume backend
  endpoints assume the backend is the source of truth, NOT a CLI
  artifact or a JSONL file.
- New backend tables get migrations + drift-guard tests + multi-
  tenant `KNOWN_ISOLATION_COVERED` entries before any UI surface
  ships against them.
- Test infrastructure stays load-bearing — the (a)-(o) invariants in
  the project-state memo are enforceable rules, not nice-to-haves.
  When in doubt about an invariant, the test pins it.

## Implications for the current "what's next" queue

| Queued item | Priority shift | Why |
| --- | --- | --- |
| Hide `/audit` nav by role | **Promote** | Operator-UX bar — viewers seeing a nav link that 403s is exactly the kind of jarring rough edge a fresh hire would stumble on. Also benefits customer-frontend (same audience-non-technical principle). |
| Tier-B secrets rotation runbook | **Hold** | Ops/founder-facing, not operator-facing. Defer until the actual deploy lands. |
| Tier-B incident runbook | **Hold** | Same as above. |
| Tier-B load test | **Hold** | Premature before there's a real pilot customer + traffic profile. |
| Operator-shard CI flake investigation | **Hold** | Backend-CI-infra, not operator-facing. Re-runs work; not blocking. |
| Pro-tier PITR (post-S1) | **Hold** | Only if a customer asks. |
| Render deploy walkthrough | **Unchanged priority** | Needed regardless; supports "robust backend" by making it actually live. |
| **NEW: Operator-GUI fresh-hire newcomer assessment** | **Add to queue** | Explicit test of "can a no-computer-experience hire operate this?" against the current GUI. Drives the next polish round with the new bar. |
| **NEW: Operator-GUI replaces CLI usage in daily-workflow.md** | **Add to queue** | Documentation surface audit: every `python -m tnv` reference in operator-facing docs gets reframed as "click X in the GUI." CLI references move to a dedicated `docs/dev/` or get deleted. |
| **NEW: Solar + substation feature audit** | **Add to queue** | What's missing on the in-focus verticals that customer-facing operators would want? Stocktake against pilot use cases. |

## Anti-priorities (explicit "do NOT")

- Do NOT add new methane / agriculture features (ADR-0025 + this
  memo). Bug fixes only.
- Do NOT add CLI-only operator features that lack a GUI surface —
  the CLI may exist for power users but the primary surface is GUI.
- Do NOT push complexity to env vars / config files that the
  operator must edit. Config UIs in the GUI; defaults that work
  out of the box for ≥90% of operators.
- Do NOT defer backend invariants (multi-tenancy, audit logging,
  rate limiting, drift-guards) when adding a new feature. The
  cost of retrofitting these later is the #161 cascade pattern —
  layered bugs compounding.

## What this memo does NOT change

- ADR-0025 stays in force; this memo extends but doesn't supersede it.
- Multi-tenant isolation as "sacred" (per `terranova/CLAUDE.md`) is
  unchanged — robust backend includes this by default.
- The audit-log + rate-limit + backup invariants from #166-#171
  stand; this memo reinforces them.
- The Render hosting decision (C9, #170) is unchanged.

## How to use this memo

- **When picking the next item to work on**: weight by alignment with
  the three priorities. If a candidate item conflicts with priority
  2 (operator UX bar) — e.g. "add a new env var the operator must
  set" — reject or rescope.
- **When assessing a PR's value**: check it doesn't add new CLI-only
  surfaces to the operator workflow. CLI may exist as a power-user
  path; it must not be the only path.
- **When the priorities themselves change**: write a successor memo
  rather than amending this one. Future-me should be able to read
  the history of strategic direction.

## Cross-references

- ADR-0025 (the methane/agriculture stewardship pivot — this memo
  extends it)
- [`pilot-readiness-eval-2026-06-23.md`](pilot-readiness-eval-2026-06-23.md) (the Tier-S work that closed
  the pre-pilot gates; "robust backend" is the permanent successor)
- [`c9-hosting-target-2026-06-23.md`](c9-hosting-target-2026-06-23.md) (Render — supports robust
  backend by making it actually deployable)
- [`audit-logging-arc-2026-06-23.md`](audit-logging-arc-2026-06-23.md) (S2 — example of an arc that
  hit all three priorities: backend-first, GUI surface via the
  customer page, no operator-side CLI burden imposed by default)
