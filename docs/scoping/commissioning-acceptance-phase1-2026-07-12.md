# Commissioning Acceptance — Phase 1 (Move #5, reality-reconciled)

**Status:** In progress — PR 1 (ingestion linchpin) open 2026-07-12.
**Supersedes the Phase-1 plan in** `competitive-construction-commissioning-extension-2026-06-28.md`
**(Move #5), which was written before the `post-commissioning-inspection-arc-2026-07-02` shipped.**

## Why this memo exists (the reconciliation)

The Move #5 memo (2026-06-28) scoped commissioning acceptance as ~1000 LOC / 3
PRs of net-new work. But a **later** arc — `post-commissioning-inspection-arc-2026-07-02`
— already shipped most of the customer-facing value:

- ✅ Backend `acceptance_service.py` — **IEC 62446-1** grading (pass/conditional/
  fail; critical-defect + actionable-density-per-MW thresholds).
- ✅ `GET /inspections/{id}/acceptance` + `AcceptanceRead`.
- ✅ Frontend `AcceptanceBanner` ("Post-Commissioning Acceptance · IEC 62446-1").
- ✅ Report integration (`report_service` injects acceptance + stamps
  `template_version="commissioning-v1"` when `inspection_type==post_commissioning`).
- ✅ `InspectionType` enum (`routine` | `post_commissioning`) on `Inspection`.

So the memo's **PR γ is substantially done**, and the memo's **standard (62446-2)
was a scoping-stage error** — 62446-1 (shipped) governs PV commissioning; 62446-3
(O&M IR thermography) is already used for routine.

## Locked decisions (AskUserQuestion 2026-07-12)

- **Standard = keep IEC 62446-1** (shipped + live; no relabel, no license gate).
- **Lifecycle model = reuse `inspection_type`** (per-inspection), NOT a new
  site-level `stage` tag. Commissioning is a one-time per-flight EVENT, not a
  permanent site state — so it belongs on the inspection, matching the shipped
  model. **No migration, no parallel vocabulary.**
- **Scope = operator workflow + the customer gap** (both option 1 and 2).

## The real gap

The backend acceptance feature exists but is **unreachable from real ingestion**:
`run_ingestion` never sets `inspection_type`, so every ingested inspection is
`routine`. And the operator `tnv` app has zero commissioning concept. So the
undone work is (a) the connective tissue and (b) the operator workflow.

## Decomposition (reality-reconciled — 3 small-bite PRs)

- **PR 1 — ingestion linchpin (this PR, backend).** `terranova-ingest
  --commissioning` flag → `run_ingestion(inspection_type=POST_COMMISSIONING)` →
  set on the created/attached inspection. This makes the shipped acceptance
  banner/report reachable end-to-end from a real commissioning flight. Tests in
  `test_ingestion_pipeline.py`.
- **PR 2 — customer gap (frontend).** Inspection-list filter (routine vs
  commissioning) + a dashboard "Acceptance status" KPI keyed off
  `inspection_type==post_commissioning` (+ the existing acceptance grade).
  Playwright.
- **PR 3 — operator workflow (`tnv`).** `tnv wizard commissioning-acceptance`:
  a local IEC 62446-1 acceptance gate (hard-gate + `--allow-noncompliant`/
  `--bypass-reason` audited override, mirroring `tnv wizard preflight`), a
  `[commissioning]` block in `site.toml` (energization date, EPC contractor),
  and 3 audit events (`commissioning.acceptance_started` / `.acceptance_signed_off`
  / `.defects_categorized`). Touches `tnv/wizard/cli.py` (subparser + dispatch +
  `_PICKER_TABLE`), `tnv/wizard/site.py` writer, `tnv/audit_log.py`
  `KNOWN_EVENT_TYPES`, `tests/test_invariants.py` drift-guard, and
  `docs/operator/wizard-family.md`.

## Deferred / unchanged

- **Phase 2 (construction RGB monitoring)** stays gated per the Move #5 memo's
  trigger conditions (≥5 paid commissioning customers OR an EPC channel deal).
- **Value timing:** like the pilot-portal held at N=1, this only pays off with a
  real commissioning engagement — but the operator + ingestion plumbing is cheap
  and makes the shipped acceptance feature actually usable, so it's worth wiring.

## Cross-references

- Original Move #5 memo: `competitive-construction-commissioning-extension-2026-06-28.md`
- Shipped acceptance: `post-commissioning-inspection-arc-2026-07-02.md`,
  `app/services/acceptance_service.py`, `app/db/models.py::InspectionType`.
