# Post-commissioning inspection arc (solar) — 2026-07-02

**Status:** ✅ **SHIPPED — arc complete (2026-07-02).** α #264 (memo) · β.1 #265
(inspection_type) · β.2 #266 (acceptance service) · β.3 #267 (commissioning
report) · γ.1 #268 (acceptance endpoint) · γ.2 #269 (customer UI). End-to-end:
an inspection marked post-commissioning is graded pass/conditional/fail against
IEC 62446-1, the grade renders on the report + is exposed via API + shown as a
colour-coded banner on the customer inspection page. See **As shipped** below
for what changed vs the original plan.

## Source / why this exists

A newly built PV site gets a **baseline thermographic / EL inspection right
after commissioning** to catch construction and installation defects **while
the EPC warranty / acceptance window is still open** — DOA modules, cells
cracked from mishandling, mis-wired or reverse-polarity strings, loose
connectors, torque faults. The value proposition is sharp:

- **Urgency** — the acceptance/warranty window closes; findings after it closes
  are the owner's problem, not the EPC's.
- **Warranty-claim value** — each construction defect caught is a remediation
  the EPC eats instead of the asset owner.
- **Doubles as the YoY baseline** — the platform already computes
  year-over-year degradation; the commissioning inspection is the natural
  reference point (see the YoY arc).

Anchored to **IEC 62446-1** (commissioning + documentation/acceptance), as
distinct from IEC TS 62446-3 (the routine outdoor thermography the platform
already does).

**Primary framing (locked): EPC warranty-defect capture.** The report is
oriented toward "here is what the EPC must remediate before you sign off."

## Load-bearing decisions (locked via AskUserQuestion)

- **D1 — data model: `inspection_type` enum field on `Inspection`.**
  Add `InspectionType` (`routine` | `post_commissioning`) with a column on the
  existing `Inspection` model (default `routine` so every existing row + flow is
  unchanged). Reuses the entire pipeline — ingest, detect, defects, report, YoY;
  the type only switches the report template + turns on acceptance grading. No
  separate entity (would duplicate pipeline + multi-tenant + audit plumbing).
- **D2 — v1 scope: workflow + commissioning report template + acceptance
  pass/fail criteria.** The EPC punch-list export is explicitly a **follow-on**,
  not v1 (it needs a structured EPC/contractor entity; v1 can carry EPC as a
  simple field for the report header).
- **D3 — framing: EPC warranty-defect capture** (see above).

## PR decomposition (small-bite; each in the [[feedback-small-bite-prs]] sweet spot)

### PR β.1 — `inspection_type` model + intake wiring (~300 LOC, backend)

- `InspectionType` enum + `inspection_type` column on `Inspection`
  (migration 0012, `NOT NULL DEFAULT 'routine'` — zero behavior change for
  existing inspections).
- Surface in the Inspection create/read schemas; the create/intake path may set
  it. Admin may change it before processing (D-sub-4 below).
- New audit event `inspection.type_set` (or fold into the existing
  inspection-create event) — see audit-invariants note below.
- Backend tests; multi-tenant unaffected (plain column, still scoped through
  Site→org).

### PR β.2 — acceptance-criteria evaluation (~350 LOC, backend)

- `app/services/acceptance_service.py` — given an inspection's defects + site
  capacity_mw, grade the site **pass / conditional / fail** against IEC
  62446-1-style thresholds. Reuses the existing severity model (1–5; ≥4 =
  critical) and the view-model's `total_defects` / `critical_defects` math.
- Applies only when `inspection_type == post_commissioning`.
- Returns a structured result: `grade`, `reasons[]`, per-threshold breakdown
  (which gate tripped), defect-density-per-MW.
- Thresholds as documented, founder-tunable constants (proposed defaults in
  D-sub-1 below — **need founder confirmation**, same posture as the deferred
  substation-formula numbers).
- New audit event `inspection.acceptance_evaluated` (grade + reasons).
- Tests over the threshold boundaries (pass/conditional/fail transitions).

### PR β.3 — commissioning report template + wire acceptance (~450 LOC, backend + template)

- Commissioning report variant: acceptance-grade banner (pass/conditional/fail),
  IEC 62446-1 framing, "baseline established" callout, defect summary oriented
  to EPC remediation.
- `report_service.generate_report` branches on `inspection_type` to select the
  commissioning template + inject the acceptance result into the view model.
- Reuses the async render worker + top-50 cap already in place.
- Tests + a `scripts/render_sample_commissioning_report.py` preview (mirrors the
  quote-render sample-script pattern).

### PR γ — operator + customer surface (~400 LOC, GUI + Next.js)

- **Operator (GUI-first per strategic priority 2, CLI parity):** inspection
  intake gains a type picker (routine vs post-commissioning) — readable, no env
  vars, fresh-hire-operable.
- **Customer frontend:** inspection detail shows a type badge + the acceptance
  grade; the report download is the commissioning report.
- Playwright + operator-screen tests.

**Arc total ~1,500 LOC across ~4 implementation PRs + this memo.**

## As shipped (2026-07-02) — deltas from the plan above

The decomposition landed as **α → β.1 → β.2 → β.3 → γ.1 → γ.2** (γ split into a
backend endpoint + a frontend PR). Key changes vs the original scope:

- **γ split + re-scoped.** The plan's "PR γ — operator + customer surface (GUI +
  Next.js)" was a **misscope**: `inspection_type` is a SaaS-backend concept, and
  the operator/tnv app manages *local* inspections — it does **not** hit the SaaS
  inspections API. So there is no Qt/CLI work. γ became **γ.1 #268** (backend
  `GET /inspections/{id}/acceptance`) + **γ.2 #269** (Next.js display).
- **No "type selector on create".** There is **no customer-facing inspection
  *create* form** (inspections arrive via the processing pipeline), so γ.2 is
  **display-only**: an acceptance banner on the inspection detail page. Setting
  the type is via the API's create/update (β.1) — used by whatever ingests
  inspections, not a customer form.
- **No `inspection.acceptance_evaluated` audit event.** The backend audit log is
  **middleware-driven per-request** (`app/middleware/audit.py`), and services
  don't emit explicit events. The already-audited report-generation request
  covers it; a service-level emit would break the pattern. So **no
  `test_invariants.py` drift-guard change was needed** either. Grade
  persistence/queryability is a follow-on.
- **D-sub-2 → conditional section, not a separate template.** The reports are
  ~90% identical, so a second template would just drift; the commissioning bits
  are a `{% if acceptance %}` block in `inspection_report.html`.
- **`openapi.json` / `api.ts` not regenerated.** The frontend uses
  `(api as any)` + hand-maintained interfaces, not the generated types, so the
  acceptance hook works without a regen. It's hygiene-only (no drift test) —
  tracked as a follow-on.

## Sub-decisions — resolutions

- **D-sub-1 — acceptance thresholds — ✅ RESOLVED with founder 2026-07-02.**
  Grade = the WORSE of two signals: (a) **any critical (sev ≥4) → CONDITIONAL**
  (must be remediated before acceptance, but does NOT hard-fail); (b) **density
  of ACTIONABLE defects (sev ≥3, so soiling/low-severity excluded) per MW**:
  ≤ 1.0 → pass, ≤ 3.0 → conditional, above → fail; unknown capacity →
  conditional. Constants in `app/services/acceptance_service.py`
  (`_ACTIONABLE_SEVERITY`, `_DENSITY_PASS_MAX`, `_DENSITY_CONDITIONAL_MAX`) —
  still tune the bands against real commissioning data as it accrues.
- **D-sub-2 — template — ✅ RESOLVED: conditional section, NOT a separate file.**
  The reports are ~90% identical; a `{% if acceptance %}` block in
  `inspection_report.html` avoids a second template that would drift.
- **D-sub-3 — YoY baseline linkage — ⏳ DEFERRED (not built).** Not wired in this
  arc; a post-commissioning inspection is not yet auto-marked as the YoY
  baseline. Follow-on.
- **D-sub-4 — mutability — ⏳ DEFERRED (not built).** `inspection_type` is
  create + admin-editable via PATCH; the lock-after-processed guard was not
  added. Follow-on (cheap).
- **D-sub-5 — EPC capture — ⏳ DEFERRED (not built).** No EPC field yet; the
  structured EPC entity + punch-list export is the follow-on arc (was the D2
  tier-3 the founder deferred out of v1).

## Strategic alignment

- **Priority 1 (solar + substation only):** core solar — a new revenue-bearing
  solar workflow. ✅
- **Priority 2 (fresh-hire operator UX):** the type picker must be GUI-first
  with CLI parity, readable errors, no env vars (PR γ). ✅
- **Priority 3 (robust backend):** acceptance grading is a backend service;
  multi-tenant via existing inspection scoping; both the type-set and
  acceptance-evaluated actions hit the audit log; rate limits inherited from the
  existing endpoints. ✅

## Audit-invariants note

New events (`inspection.type_set` if added, `inspection.acceptance_evaluated`)
must be added to `tnv.audit_log.KNOWN_EVENT_TYPES` **and** the narrative + the
`expected` frozenset in `tests/test_invariants.py` (the drift-guard), per
[[reference-terranova-platform]].

## Reusable patterns leaned on

- Discriminated behavior off an enum column (like the quote arc's vertical
  discriminated union) — `inspection_type` switches template + criteria without
  forking the pipeline.
- Async render worker + top-50 cap (report-render-worker arc) — the
  commissioning report rides the same path.
- Founder-tunable documented-constant thresholds with firm numbers deferred
  until signal (substation-formula posture).
- Sample-render preview script (quote arc) for template iteration.
- GUI-first + CLI-parity two-surface symmetry with audit emission (G7 arc).
