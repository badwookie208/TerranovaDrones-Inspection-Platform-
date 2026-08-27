# EPC punch-list export arc — 2026-07-02

**Status:** ✅ **SCOPED — LBDs locked via AskUserQuestion 2026-07-02.**
Implementation PRs β.1 → γ below. The founder chose the more ambitious options
(structured Contractor entity + both CSV & branded PDF), so this is a
full multi-PR arc, not a lightweight add-on.

**Successor to:** the post-commissioning inspection arc
([`post-commissioning-inspection-arc-2026-07-02.md`](post-commissioning-inspection-arc-2026-07-02.md)), where this was the deferred
tier-3 item (D2 "+ EPC punch-list export") and D-sub-5 ("EPC capture"). The
acceptance report says *"here's what the EPC must remediate before you sign
off"*; **this arc produces the actionable list the EPC works from.**

## Why this exists

A post-commissioning acceptance report grades a new site pass/conditional/fail,
but the EPC needs a **per-defect remediation list** — every construction defect,
where it is, how bad, and what to do — to actually fix things within the
warranty window. Today the defects live in the platform but there's no export
framed for the EPC to work (and later verify against). A punch-list closes that
loop and makes the acceptance report *actionable*, not just a grade.

## Load-bearing decisions (LOCKED via AskUserQuestion 2026-07-02)

- **D1 — ✅ Structured `Contractor` entity** (not a free-text field). A dedicated
  model like `Customer`: org-scoped, CRUD, linkable to sites/inspections. More
  upfront plumbing, but enables EPC-facing views / portfolios / logins later.
- **D2 — ✅ Both CSV + branded PDF.** CSV for the EPC's CMMS/tracker import; a
  WeasyPrint branded punch-list (grouped by asset, addressed to the EPC) for
  hand-off. Full package, shipped across two PRs.
- **D3 — ✅ Any inspection, featured on commissioning.** The export works for any
  inspection (routine O&M benefits too); the download is featured on
  post-commissioning reports where it matters most.
- **D4 — ✅ List everything, flag severity.** Include ALL defects with a severity
  column (no soiling filter) so the EPC can filter/sort; nothing hidden from the
  remediation list. Columns: defect id · class/type · severity (1–5) · asset
  address (INV/STR/MOD or bay path) · lat/lon · ΔT °C · recommended action ·
  estimated annual loss · status.
- **D5 — Bearer-auth'd download endpoints** (technical default). `GET
  /api/v1/inspections/{id}/punch-list.csv` (`text/csv`) + `.pdf`
  (`application/pdf`), `Content-Disposition: attachment`, admin-role-gated,
  org-scoped (404 cross-org), added to `KNOWN_ISOLATION_COVERED`. Frontend
  fetch+blob (Bearer pattern from the quote PDF).

## Decomposition (small-bite)

- **α** — this memo. ✅
- **β.1 — Contractor entity (~500 LOC, backend).** `Contractor` model
  (org-scoped: name, contact_name, contact_email, phone, notes) + migration;
  `contractor_id` nullable FK on **Site** (the EPC that built the site) +
  migration; schemas + `contractor_service` CRUD + `/api/v1/contractors`
  endpoints (admin-gated, org-scoped); isolation coverage; tests.
- **β.2 — punch-list CSV (~350 LOC, backend).** `punch_list_service.py` builds
  the CSV from an inspection's defects (reuse the report view-model's
  defect/asset-address helpers) with the D4 columns + an EPC/site header;
  `GET /inspections/{id}/punch-list.csv` endpoint; isolation; tests.
- **β.3 — branded PDF punch-list (~400 LOC, backend + template).** WeasyPrint
  template (addressed to the Site's Contractor, grouped by asset, severity-
  flagged) like the quote/commissioning reports; `.pdf` endpoint; sample-render
  script; tests.
- **γ — frontend (~300 LOC).** "Download EPC punch-list" (CSV + PDF) on the
  inspection detail / reports card via fetch+blob; featured on post-commissioning;
  a minimal Contractor picker on the site (assign the EPC). Playwright.

## Strategic alignment

- **Priority 1 (solar):** core solar EPC-warranty value; extends the
  post-commissioning wedge. ✅
- **Priority 2 (fresh-hire UX):** one obvious download button; no env vars. ✅
- **Priority 3 (robust backend):** org-scoped + admin-gated + isolation-covered
  export endpoint; audited by the existing per-request middleware. ✅

## Remaining open questions (resolve mid-arc; non-blocking)

1. **EPC logins?** Is the EPC ever a platform user (own login / portfolio view),
   or purely a record the asset-owner org manages? The structured `Contractor`
   entity (D1) keeps this door open; v1 builds it as an org-owned record only.
2. ✅ **Low-severity filtering** — resolved (D4): list everything, flag severity.
3. **EPC-tracker header fields** — do any customers need PO number / contract ref
   columns for their CMMS import? Add to the CSV header if a real EPC asks;
   v1 ships the D4 column set.

## Reusable patterns to lean on

- Bearer-auth'd binary download via fetch+blob (quote PDF arc).
- View-model defect/asset-address helpers (report view_model) for the columns.
- Admin-cross-org-by-design + `KNOWN_ISOLATION_COVERED` documentation pattern.
- WeasyPrint template + sample-render script (quote/commissioning) for the
  optional PDF.
