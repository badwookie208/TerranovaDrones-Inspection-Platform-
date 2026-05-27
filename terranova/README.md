# Terranova Inspection Platform

Drone-based asset inspection for industrial infrastructure. v1 ships solar; substation, oil & gas, and agriculture are scaffolded for later verticals.

## What This Is

Terranova ingests drone imagery (thermal + RGB) from solar sites, runs defect detection, correlates findings with inverter/SCADA production data, and delivers prioritized, financially-quantified action lists to asset managers and O&M teams.

**Differentiation:** unlike Raptor Maps and Zeitview, we tie drone-detected module defects to actual string-level production data to surface what's worth a truck roll vs. what's not. The founder is a former GE Vernova solar field service technician — domain expertise is baked into the product.

## Quick Links

- [Architecture](./docs/ARCHITECTURE.md) — system design, stack, conventions
- [Local Setup](./docs/SETUP.md) — get the stack running on your machine
- [Build Log](./docs/BUILD_LOG.md) — what's been built, what's known-broken
- [Contributing](./docs/CONTRIBUTING.md) — branching, PRs, code review
- [Glossary](./docs/GLOSSARY.md) — solar terms, defect codes, acronyms
- [Security](./docs/SECURITY.md) — security posture

## Tech Stack (TL;DR)

| Layer       | Choice                                          |
|-------------|-------------------------------------------------|
| Backend     | Python 3.11, FastAPI, SQLAlchemy 2, Alembic     |
| Database    | Postgres 15 + PostGIS                           |
| Frontend    | Next.js 14 (App Router), TypeScript, Tailwind   |
| UI library  | shadcn/ui + Radix                               |
| Maps        | Mapbox GL JS + Deck.gl                          |
| Auth        | Clerk                                           |
| ML pipeline | DJI Terra (v1) → custom models (v2)             |
| Storage     | S3 (production), MinIO (local dev)              |
| Hosting     | AWS (ECS Fargate, RDS, S3), Vercel (frontend)   |
| Monitoring  | Sentry + PostHog                                |

## Repository Structure

```
/
├── backend/           # FastAPI app, SQLAlchemy models, Alembic migrations
├── frontend/          # Next.js app
├── ml/                # Model training, inference scripts (separate service)
├── ingestion/         # CLI + workers for DJI Terra output processing
├── shared/            # TypeScript types generated from OpenAPI
├── infrastructure/    # Docker, docker-compose, Terraform (later)
├── parked/            # Scaffolded code for non-v1 verticals
│   ├── substation/
│   ├── oil_gas/
│   └── agriculture/
├── prompts/           # Versioned prompts used to drive AI agents
├── docs/              # All long-form documentation
└── README.md          # You are here
```

## Project Status

See [BUILD_LOG.md](./docs/BUILD_LOG.md) for current state. Initial setup phase — work through `/prompts/` in numbered order.

## Who This Is For

If you're reading this, you're probably one of:

1. **The founder** revisiting the project after time away
2. **A contract engineer** hired to extend the platform — start with SETUP.md, then ARCHITECTURE.md, then pick a ticket
3. **An AI coding agent** working on a feature — read this, the architecture doc, the build log, and the relevant prompt in `/prompts` before writing code
4. **A potential investor or customer** doing technical diligence — see ARCHITECTURE.md for the system overview and SECURITY.md for our posture

## Getting Started (5 minutes)

```bash
# Clone (skip if already in repo)
git clone https://github.com/terranova/terranova-inspection-platform.git
cd terranova-inspection-platform

# 1) Env files
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env.local

# 2) Bring up Postgres + MinIO + backend
docker-compose -f infrastructure/docker-compose.yml up -d
# Wait ~10s for the postgres healthcheck to pass

# 3) Apply migrations
docker-compose -f infrastructure/docker-compose.yml exec backend \
  alembic upgrade head

# 4) Seed dev dataset
#    Org "Terranova Demo", 2 users, 1 site (420MW), 8k modules, 1 inspection, ~80 defects
docker-compose -f infrastructure/docker-compose.yml exec backend \
  python -m app.scripts.seed_dev

# 5) Verify
curl http://localhost:8000/health
# Open the OpenAPI / Swagger UI:
#   http://localhost:8000/docs
```

If something doesn't work, see `docs/SETUP.md` for troubleshooting.

### Dev authentication (no Clerk required locally)

`docker-compose` sets `AUTH_DEV_BYPASS=true`, which makes the auth middleware
accept tokens of the form `Bearer dev-<email>` and look the user up by email.
This is the same code path as production except the JWT step is skipped, so
all auth-aware routes work end-to-end without provisioning a Clerk tenant.

```bash
TOKEN="Bearer dev-admin@terranova.dev"

# Inspect your org
curl -H "Authorization: $TOKEN" http://localhost:8000/api/v1/organizations/me

# List sites
curl -H "Authorization: $TOKEN" http://localhost:8000/api/v1/sites

# Create a site
curl -X POST http://localhost:8000/api/v1/sites \
  -H "Authorization: $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"My Test Site","vertical":"solar","capacity_mw":50,"centroid":{"lat":36.0,"lng":-115.0}}'

# List defects sorted by severity (≥4 only)
curl -H "Authorization: $TOKEN" \
  "http://localhost:8000/api/v1/defects?severity_min=4&page=1&page_size=10"

# Acknowledge a defect (sets acknowledged_at + acknowledged_by automatically)
curl -X PATCH http://localhost:8000/api/v1/defects/<defect_id> \
  -H "Authorization: $TOKEN" -H "Content-Type: application/json" \
  -d '{"status":"acknowledged"}'
```

### Frontend

```bash
cd frontend
npm install
# Regen TypeScript types from a running backend (one-shot):
npm run gen:types
npm run dev
# Open http://localhost:3000
```

By default `frontend/.env.example` sets `NEXT_PUBLIC_AUTH_DEV_BYPASS=true`,
so the app skips Clerk and uses the dev-login page to pick a seeded email
(`admin@terranova.dev` or `analyst@terranova.dev`). Make sure the backend
also has `AUTH_DEV_BYPASS=true` and that you've run `seed_dev`.

To use real Clerk: set `NEXT_PUBLIC_AUTH_DEV_BYPASS=false`, provide
`NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` + `CLERK_SECRET_KEY`, and provision the
matching User rows in the DB (Clerk webhook integration arrives in a later
prompt; in the meantime the seed script's `clerk_user_id` values are
placeholders).

### Running the test suite

`docker-compose up -d postgres` creates a `terranova_test` database alongside
`terranova`. With it running:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest -v
# coverage report
pytest --cov=app --cov-report=term-missing
```

## Core Concepts (Read This Before Writing Code)

### 1. Multi-tenancy is enforced at the DB query level
Every query that touches user data MUST scope by `organization_id`. Enforced by middleware that injects the user's org into every request context. Never query across orgs without explicit reason and code review.

### 2. The data model is intentionally generic across verticals
`Site → Asset → Defect` works for solar, substations, and oil & gas without schema changes. Vertical-specific behavior lives in the application layer, not in the schema. Resist the urge to add solar-specific columns.

### 3. Assets are hierarchical with `parent_id`
A solar module's parent is a string, whose parent is a combiner, whose parent is an inverter. Queries that need the full path use a recursive CTE. Don't denormalize.

### 4. Defects always carry estimated dollar impact
Every defect must compute `estimated_annual_loss_usd` at ingestion time using the site's `settings` (kwh_price, sun_hours, module_wp). Dollars are how asset managers think; metrics like delta-T are secondary.

### 5. Reports are immutable
A generated `Report` row points to an immutable PDF in S3. Regenerating creates a new version, never overwrites. Customers occasionally reference reports months later in disputes.

### 6. DJI Terra is the v1 CV engine; replaceable later
Defect detection is currently outsourced to DJI Terra. When we move to custom models in v2, the interface stays the same. Don't couple business logic to Terra-specific behavior outside `/ingestion`.

### 7. Inverter correlation is rule-based, not ML-based
See `app/services/correlation_rules.py`. Rules are evaluated in order, first match wins. Enterprise customers need explainable, auditable findings.

### 8. We don't roll our own auth
Clerk handles signup, login, MFA, password reset, SSO. Backend validates JWTs. If you find yourself writing auth logic outside of middleware, stop.

## Where Things Live

- **Database models:** `/backend/app/db/models.py`
- **API routes:** `/backend/app/api/v1/`
- **Business logic:** `/backend/app/services/`
- **Background tasks:** `/backend/app/workers/`
- **Frontend pages:** `/frontend/src/app/`
- **Frontend components:** `/frontend/src/components/`
- **Report templates:** `/backend/app/reporting/templates/`
- **Correlation rules:** `/backend/app/services/correlation_rules.py`

## Conventions

- **Python:** Black + Ruff, type hints everywhere, async by default
- **TypeScript:** strict mode, no `any` without an `// eslint-disable` comment
- **Naming:** `snake_case` in Python/SQL, `camelCase` in TS, `PascalCase` for components
- **Commits:** Conventional Commits (`feat:`, `fix:`, `chore:`, etc.)
- **Branches:** `feature/short-description`, `fix/short-description`
- **PRs:** Required for `main`, must pass CI, must have a passing manual review checklist
- **Tests:** New endpoints require a test. Coverage threshold: 70% backend.

## Working With AI Agents

Most of this codebase is built with AI coding agents (primarily Claude Code). If you're an agent reading this:

- Read `docs/ARCHITECTURE.md` and `docs/BUILD_LOG.md` before writing code
- Find the relevant prompt in `/prompts/` for context on intent
- Match existing patterns; don't introduce a new ORM, state library, or auth flow
- Run tests before declaring a task complete
- Update `BUILD_LOG.md` with what you changed
- If you're unsure, surface the question instead of guessing

If you're a human working alongside agents:

- Cap concurrent agents at 2–3, with clear scope per agent
- Review every PR before merge
- Keep the architecture doc as your source of truth
- When agents go in circles, the issue is usually missing context, not capability

## Operational Notes

### Costs (rough monthly, low traffic)

- AWS: $200–600 (ECS, RDS, S3, CloudFront)
- Vercel (frontend): $0–20
- Clerk: $0 (free tier <10K MAU)
- Mapbox: $0 (free tier <50K loads/month)
- Sentry: $0–26
- PostHog: $0 (self-hosted or free tier)
- DJI Terra license: tracked separately on the workstation
- AI subscriptions (Claude, Cursor): $200–400

Total dev-stage burn: $500–1,200/month before salaries.

### Deployment

- **Frontend:** auto-deploys to Vercel from `main`
- **Backend:** GitHub Actions → ECR → ECS Fargate on merge to `main`
- **Migrations:** run manually via `alembic upgrade head` against prod RDS
- **ML inference:** runs on a dedicated EC2 g5.xlarge, manually managed for v1

## Common Gotchas

- **Mapbox tokens are scoped:** public token in frontend can only render maps; uploads/tiling use a separate secret token in backend
- **Alembic migrations need PostGIS:** if a new migration creates a Geometry column, the `postgis` extension must be enabled
- **Terra exports vary by version:** ingestion script handles both shapefile and CSV; check `ingestion/terra_parser.py` if a customer's export looks odd
- **R-JPEG vs regular JPEG:** thermal images from DJI cameras are R-JPEG with embedded radiometric data; processing them as regular JPEG loses temperature values
- **Solar capture time matters:** thermal data captured below 600 W/m² irradiance is unreliable

## Roadmap

- **Q2 2026:** Solar v1 shipped, 3–5 paying customers
- **Q3 2026:** Custom ML models replace Terra for primary defect detection
- **Q4 2026:** Substation vertical activated
- **2027:** CMMS integrations (Maximo first), oil & gas vertical
- **2028:** Multi-vertical platform at enterprise scale

## Founder & Domain Context

The founder is a GE Vernova solar field service technician. The product is informed by what's broken in current inspection vendors from the perspective of someone who actually shows up after the report gets filed. When in doubt about whether a feature is right, the test is: "does this help the field tech do their job, or does it just look good in a demo?"

This isn't a generic SaaS. It's a domain-specific tool. Match the depth of domain knowledge in the code — if you don't know what a bypass diode is, look it up before writing code that touches `bypass_diode` defects.

See `docs/GLOSSARY.md` for terms.

## License

Proprietary. All rights reserved. Not open source.

---

*Last updated: see git log. If this document is more than 30 days stale and reality has diverged, that's a bug — file it or fix it.*
