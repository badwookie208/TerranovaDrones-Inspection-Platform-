# Documents Hub

**Status:** Feature-complete — PR 1 (backend aggregation endpoint) merged; PR 2
(frontend `/documents` page) open 2026-07-12.
**Started:** 2026-07-12. Third "portal depth" arc (after notifications hub +
role hardening).

## Why

Every downloadable customer PDF today lives on a different page — reports on
`/reports`, invoices on `/invoices`, quotes on `/quotes` (no download!), punch
lists buried on inspection detail. There's no single place to find "all my
documents." A doc-surface audit confirmed the types and the gaps.

## Load-bearing decisions (locked via AskUserQuestion 2026-07-12)

- **Hub depth = a TRUE aggregated list**, not a link-out index. A new backend
  `GET /api/v1/documents` unions all types into normalized rows; the frontend
  renders one sortable/filterable list with inline downloads. (Client-side
  merge was rejected: reports have no flat list — only per-inspection — and
  punch lists have no rows at all, so the join/synthesis must live server-side.)
- **All four document types** in scope: inspection reports, EPC punch lists,
  invoices, quotes. Including quotes requires adding a customer quote-PDF route
  (`GET /quotes/mine/{id}/pdf`), since the existing quote PDF route is
  `require_staff` only — customers can't download their quotes today.

## Key facts from the audit

| Type | List today | Customer PDF today | Hub row source |
|---|---|---|---|
| Report | per-inspection only (`GET /inspections/{id}/reports`) | ✅ stored object-store URL (`pdf_url`) | join Report→Inspection→Site |
| Invoice | ✅ `GET /invoices/mine` | ✅ `GET /invoices/mine/{id}/pdf` | org-scoped query |
| Quote | ✅ `GET /quotes/mine` | ❌ staff-only PDF → **add `/mine/{id}/pdf`** | org-scoped query |
| Punch list | ❌ none | ✅ `GET /inspections/{id}/punch-list.pdf` (render-on-demand) | **synthesize** 1 row per inspection with ≥1 `visible_to_customer` defect |

- Scoping helpers: `org_access.accessible_org_ids` (all four) + `site_access.
  visible_site_ids` (reports/punch lists — returns `None` = no restriction for
  admin/analyst/viewer/staff, a set only for field_tech).
- Two download mechanisms: reports = direct object-store URL (frontend
  `toPublicUrl`); invoice/quote/punch = bearer-auth blob fetch of a
  render-on-demand `/api/v1` route. The row carries `download_kind`
  (`object_url` | `api_pdf`) so the frontend dispatches correctly.
- Invoice `number` is derived `INV-{id:05d}` (`invoice_service._number`).
- Documents are READ/consume surfaces → `get_current_user`, all roles (a
  viewer can view/download their org's documents). Not gated by the
  role-hardening write rules.

## Decomposition

- **PR 1 — backend (this PR).** `GET /api/v1/documents?kind=` →
  `DocumentList{items:[DocumentRow], total}`, normalized rows
  `{kind, title, date, site_id, site_name, inspection_id, status, version,
  download_url, download_kind}`, sorted newest-first, org+site-scoped.
  `document_service` unions the 4 sources (reports/invoices/quotes queries +
  synthesized punch-list rows). Adds `GET /quotes/mine/{id}/pdf`
  (`get_current_user`, org-scoped). Registers both in the multi-tenant
  isolation drift-guard. Tests: `test_documents.py`.
- **PR 2 — frontend.** `/documents` page + sidebar nav entry + `use-documents`
  hook; unified list with a type filter + per-row download dispatch (object_url
  vs api_pdf blob fetch). Playwright.

## Notes

- v1 returns the full sorted list (bounded per org) with an optional `kind`
  filter — no pagination (documents per org are modest; frontend filters/searches
  client-side). Revisit if a customer accumulates thousands.
- No new tables/migrations — pure aggregation over existing rows.
