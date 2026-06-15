# Terranova Frontend

Next.js 14 web app — the **customer-facing** surface for the Terranova Inspection Platform.

This is one of two operator-relevant surfaces in the monorepo. The other is the desktop GUI (`terranova_operator/`) + the CLI (`tnv/`). This frontend is what an **asset manager** at a customer organization sees after signing in to review inspections, defects, and reports for their portfolio.

See [`../README.md`](../README.md) for the top-level Terranova Inspection Platform overview, [`../CLAUDE.md`](../CLAUDE.md) for engineering rules, and [`../docs/`](../docs/) for architecture / setup / glossary.

## Two audiences, one app

Routes split by audience:

| Route group | Audience | Notes |
|---|---|---|
| `/` → `/dashboard`, `/sites`, `/inspections`, `/reports`, `/defects`, `/settings`, `/help` | **Asset manager (customer)** | Default after sign-in; portfolio overview + drill-downs |
| `/field/sites/[siteId]` | **Field crew (maintenance dispatched to fix defects)** | Mobile-shaped; offline Mapbox tile prefetch; bottom-sheet UI |
| `/sign-in`, `/sign-up` | Clerk-managed auth | Public |
| `/dev-login` | Local dev only | Active when `NEXT_PUBLIC_AUTH_DEV_BYPASS=true` |

Both audiences hit the same FastAPI backend; multi-tenancy is enforced server-side per the rule in [`../CLAUDE.md`](../CLAUDE.md) ("Multi-tenancy is sacred").

## Stack

| Layer | Choice |
|---|---|
| Framework | Next.js 14 App Router, TypeScript |
| Auth | Clerk (`@clerk/nextjs`) |
| Data | TanStack Query + `openapi-fetch` typed client |
| Types | Generated from `../backend/openapi.json` via `npm run gen:types` |
| UI | shadcn/ui + Radix + Tailwind |
| Maps | Mapbox GL JS + Deck.gl |
| Telemetry | Sentry (errors) + PostHog (analytics) |
| Tests | Vitest (unit) + Playwright (e2e) |

## Local dev

```bash
# 1. Install deps
npm install

# 2. Set env (see "Environment variables" below)
cp .env.example .env.local  # then edit

# 3. Boot the dev server
npm run dev   # http://localhost:3000

# 4. (One-time per backend-schema change) regenerate API types
npm run gen:types
```

Requires the FastAPI backend running locally (see [`../docs/SETUP.md`](../docs/SETUP.md)). Set `NEXT_PUBLIC_AUTH_DEV_BYPASS=true` to skip Clerk and use the `/dev-login` page during local work.

### Environment variables

| Var | Purpose |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | FastAPI backend root (e.g. `http://localhost:8000`) |
| `NEXT_PUBLIC_AUTH_DEV_BYPASS` | `true` to disable Clerk + enable `/dev-login` |
| `NEXT_PUBLIC_MAPBOX_TOKEN` | Mapbox GL access token |
| `NEXT_PUBLIC_S3_PUBLIC_URL` | Public origin for object storage (MinIO `http://localhost:9000` for local; CloudFront / S3 origin for prod). The Reports page falls back to a dev-only diagnostic message when this is unset and `NODE_ENV !== 'production'`. |
| `NEXT_PUBLIC_TITILER_BASE_URL` | TiTiler endpoint for orthomosaic raster tiles (site-detail map overlay) |
| `CLERK_*` | Standard Clerk publishable + secret keys (see Clerk docs) |
| `NEXT_PUBLIC_HELP_CAL_URL` | Cal.com booking link surfaced on `/help` for the founder-feedback CTA (defaults to `https://cal.com/terranova/feedback`) |
| `NEXT_PUBLIC_DOCS_URL` | Docs URL surfaced on `/help` (defaults to the GitHub docs tree) |
| `NEXT_PUBLIC_STATUS_URL` | Public status page surfaced on `/help` (defaults to `https://status.terranova.dev`) |
| `NEXT_PUBLIC_SENTRY_DSN`, `NEXT_PUBLIC_POSTHOG_KEY` | Telemetry; safe to leave unset in local dev |

The canonical list lives in [`.env.example`](./.env.example) — copy that file to `.env.local` and fill in the values you need. Any new var added to the app should land in `.env.example` first; this table is a curated digest, not the source of truth.

## Vocabulary — bridging the two products in this monorepo

The repo carries **two products** with their own vocabularies; understanding the mapping prevents confusion when an operator (who uses the drone-platform CLI) reviews what their customer sees in this app.

| Concept | `tnv/` drone platform (operator-facing) | `terranova/` inspection SaaS (this app) |
|---|---|---|
| Raw thermal/visual observation | `anomaly` (per IEC TS 62446-3) | `anomaly` (same term, used in the glossary for thermal observations) |
| Classified failure mode | `anomaly_classification` field on `anomalies.json` | `defect` (separate first-class entity with `defect_code`, `defect_type_id`, `defect_count`) |
| Deliverable list of findings | `punchlist` (XLSX + KML + GeoJSON exports) | Sites / Inspections / Reports views (web UI + PDF) |
| Where the data lives | Per-site `analysis/anomalies.json` | Postgres `defects` table; PDFs in S3 / MinIO |

**Why the term split**: `terranova/` separates the thermal observation (anomaly) from the classified problem (defect = "bypass diode failure", "PID", "soiling") so the asset manager's web UI surfaces actionable, dollar-quantified findings. `tnv/` collapses both into "anomaly" because the drone-side pipeline doesn't surface dollars — the financial layer is added by the backend during ingestion. See [`../docs/GLOSSARY.md`](../docs/GLOSSARY.md) §Defects for the canonical asset-manager terminology + [`../../docs/operator/daily-workflow.md`](../../docs/operator/daily-workflow.md) for the CLI / operator vocabulary.

If you're an operator reviewing what your customer sees: when this app shows "12 defects", that's the same dataset your `anomalies.json` carries, just classified + dollarized for the asset-manager audience.

## Project structure

```
src/
├── app/
│   ├── (app)/             # Authenticated customer routes (asset-manager audience)
│   │   ├── dashboard/     # Portfolio overview — KPIs + needs-attention + recent activity
│   │   ├── sites/         # Site list + site detail (map + defect rail + correlation tab)
│   │   ├── inspections/   # Inspection list + inspection detail
│   │   ├── reports/       # Report list + report PDF viewer
│   │   ├── defects/[id]/  # Defect detail / slide-over
│   │   ├── settings/      # Org settings
│   │   └── help/          # In-app help
│   ├── field/sites/[siteId]/  # Field-crew route (offline-capable)
│   ├── sign-in, sign-up/      # Clerk
│   ├── dev-login/             # Local-only auth bypass
│   ├── layout.tsx             # Root layout
│   └── page.tsx               # `/` → routes to dashboard / sign-in / dev-login
├── components/            # Page-level + shared UI
├── hooks/                 # TanStack Query hooks (use-sites, use-defects, …)
├── lib/                   # auth, analytics, storage-url, map-prefetch
├── types/                 # Generated API types (don't hand-edit)
└── middleware.ts          # Clerk route protection + dev bypass
```

## Tests

- `npm test` — Vitest unit tests
- `npm run test:e2e` — Playwright end-to-end (requires the dev server + a backend)
- `npm run test:e2e:ui` — Playwright UI runner

CI shards: see top-level `.github/workflows/` for the `playwright (terranova frontend)` job that runs on every PR.

## Where to file friction

- Backend / API issues → see the FastAPI `app/` README under `../backend/`.
- Operator-facing CLI / desktop GUI issues → see `../../docs/operator/`.
- Customer-experience UX issues in this app → flag in the next sprint planning; the `track('...')` PostHog events feed into the iteration loop.

## Intentional framing — read before "professionalizing" the Help page

The `/help` page intentionally uses early-stage-startup voice: "Talk to the founder. Files-and-tickets feedback works, but real conversations move the product fastest." There's no Customer Success team yet — the founder IS support, by design, while the product is still v0/v1 and founder-led discovery is the fastest feedback loop. This framing is consistent with the parent [`../CLAUDE.md`](../CLAUDE.md)'s working-style rules.

A future PR that "professionalizes" the Help page (replacing the founder-call CTA with a ticket form, removing the personal voice, etc.) is **load-bearing**, not cosmetic — it should require explicit founder approval per the same rule that gates LLM-replacing-rules-engine decisions in `../CLAUDE.md`. The customer's expectation is set by what they see here; once it shifts to "open a ticket", going back to "talk to the founder" reads as a regression.
