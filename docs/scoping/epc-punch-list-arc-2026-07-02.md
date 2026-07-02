# EPC punch-list export arc — 2026-07-02 (SCOPING DRAFT)

**Status:** 🟡 **SCOPING DRAFT — load-bearing decisions PROPOSED, pending
founder confirmation.** Written while the founder was away; the LBDs below are
recommendations, not locked. Confirm D1–D5 (via AskUserQuestion) before any
implementation PR.

**Successor to:** the post-commissioning inspection arc
(`post-commissioning-inspection-arc-2026-07-02.md`), where this was the deferred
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

## Proposed load-bearing decisions (CONFIRM before code)

- **D1 — EPC/contractor capture: free-text field on Site (v1), not a structured
  entity.** Add `epc_name` (+ maybe `epc_contact_email`) to `Site`. Rationale:
  matches the post-commissioning arc's D-sub-5 lean; a structured EPC/Contractor
  entity (like Customer) is only worth it once EPCs span multiple sites/portfolios
  or need their own logins — defer until there's signal. **Alt:** structured
  `Contractor` entity now (more upfront, enables EPC-facing views later).
- **D2 — export format: CSV first, PDF follow-on.** CSV imports cleanly into the
  EPC's CMMS / tracker (the actual workflow). A branded PDF punch-list is nice
  for hand-off but secondary. **Recommend CSV in β.1; PDF as an optional γ.**
  **Alt:** both in one PR.
- **D3 — scope: generic per-inspection export, surfaced on commissioning.** The
  export mechanism should work for any inspection (a defect punch-list helps
  routine O&M too), but the button is featured on post-commissioning reports
  where it matters most. **Alt:** restrict to post_commissioning only.
- **D4 — columns.** Proposed: defect id · class/type · severity (1–5) · asset
  address (INV/STR/MOD or bay path) · lat/lon · ΔT °C · recommended action ·
  estimated annual loss · status. Confirm the set + order with the founder (EPC
  audience).
- **D5 — delivery: Bearer-auth'd download endpoint.** `GET
  /api/v1/inspections/{id}/punch-list.csv` returning `text/csv` with
  `Content-Disposition: attachment; filename="punch-list-<site>-<date>.csv"`,
  admin-role-gated, org-scoped (404 cross-org). Frontend fetch+blob download
  (the Bearer pattern from the quote PDF, since `<a href>` can't carry the
  token). Add the route to `KNOWN_ISOLATION_COVERED`.

## Proposed decomposition (small-bite; ~confirm after LBDs)

- **α** — this memo (+ LBD confirmation).
- **β.1 — backend (~350 LOC).** `epc_name` (+contact) on Site (migration);
  `punch_list_service.py` building the CSV from an inspection's defects (reuse
  the defect/asset-address helpers the report view-model already has);
  `GET /inspections/{id}/punch-list.csv` endpoint; isolation coverage; tests.
- **β.2 — frontend (~200 LOC).** "Download EPC punch-list (CSV)" button on the
  inspection detail / reports card (fetch+blob); featured on post-commissioning.
  Playwright.
- **γ (optional) — branded PDF punch-list** (~300 LOC). WeasyPrint template like
  the quote/commissioning reports, addressed to the EPC, grouped by asset.

## Strategic alignment

- **Priority 1 (solar):** core solar EPC-warranty value; extends the
  post-commissioning wedge. ✅
- **Priority 2 (fresh-hire UX):** one obvious download button; no env vars. ✅
- **Priority 3 (robust backend):** org-scoped + admin-gated + isolation-covered
  export endpoint; audited by the existing per-request middleware. ✅

## Open questions for the founder (beyond D1–D5)

1. Is the EPC the **buyer** here, or is the asset owner buying and handing the
   EPC the list? (Affects whether EPCs ever get logins → D1.)
2. Should the punch-list **exclude low-severity noise** (soiling) like the
   acceptance density does, or list everything? (Lean: everything, but flag
   severity so the EPC can filter.)
3. CSV column set + any customer/EPC-specific header fields (PO number, contract
   ref) needed for their tracker import.

## Reusable patterns to lean on

- Bearer-auth'd binary download via fetch+blob (quote PDF arc).
- View-model defect/asset-address helpers (report view_model) for the columns.
- Admin-cross-org-by-design + `KNOWN_ISOLATION_COVERED` documentation pattern.
- WeasyPrint template + sample-render script (quote/commissioning) for the
  optional PDF.
