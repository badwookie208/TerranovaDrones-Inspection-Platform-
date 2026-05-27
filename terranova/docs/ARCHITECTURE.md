# Architecture

## System Overview

Terranova is a multi-tenant SaaS platform that:

1. Ingests drone-captured imagery (thermal R-JPEG + RGB) from solar sites
2. Processes imagery through DJI Terra (v1) or custom ML models (v2) to detect defects
3. Correlates defects with inverter/SCADA production data via a rule-based engine
4. Delivers prioritized, financially-quantified findings to asset managers via a web platform and PDF reports

The data model is generic across verticals (solar, substation, oil & gas, agriculture). Solar is the v1 vertical; the others are scaffolded.

## Stack

| Layer | Choice | Reasoning |
|-------|--------|-----------|
| Backend | FastAPI 0.110+, Python 3.11+ | Async-first, OpenAPI auto-gen, mature ecosystem |
| ORM | SQLAlchemy 2.0 async + asyncpg | Modern async, type-safe |
| Migrations | Alembic | Standard with SQLAlchemy |
| Database | Postgres 15 + PostGIS | Spatial queries critical for asset/defect geo |
| Frontend | Next.js 14 App Router, TypeScript strict | SSR for fast loads, modern React patterns |
| UI | shadcn/ui + Radix + Tailwind | Modern, clean defaults, AI-agent friendly |
| Maps | Mapbox GL JS + Deck.gl | Handles 10K+ defect markers without jank |
| State/data | TanStack Query | Caching, loading states, refetching |
| Forms | React Hook Form + Zod | Type-safe forms, runtime validation |
| Auth | Clerk | Don't build auth |
| File storage | S3 (prod) / MinIO (dev) | Standard |
| Reports | WeasyPrint (HTML→PDF, server-side) | Print-quality CSS support |
| Hosting | AWS ECS Fargate (backend), Vercel (frontend), RDS (DB) | Reasonable cost, low ops |
| Observability | Sentry + PostHog | Errors + product analytics |

## Folder Structure

```
/
├── backend/
│   ├── app/
│   │   ├── api/v1/              # FastAPI routers (one per resource)
│   │   ├── db/                  # SQLAlchemy models, session
│   │   ├── services/            # Business logic (correlation_rules, etc.)
│   │   ├── workers/             # Background jobs (Celery/Arq later)
│   │   ├── reporting/           # Report generation, templates
│   │   ├── scripts/             # CLI utilities (seed_dev, etc.)
│   │   ├── middleware/          # Auth, logging, error handling
│   │   ├── core/                # Config, constants
│   │   └── main.py              # FastAPI app instance
│   ├── alembic/                 # DB migrations
│   ├── tests/                   # pytest tests
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── app/                 # Next.js App Router pages
│   │   ├── components/
│   │   │   ├── ui/              # shadcn-generated, don't edit
│   │   │   └── ...              # Custom components
│   │   ├── lib/                 # API client, utilities
│   │   ├── hooks/               # Custom React hooks
│   │   └── types/               # Generated from OpenAPI
│   ├── package.json
│   └── next.config.js
├── ml/
│   └── ...                      # Model training, inference service
├── ingestion/
│   ├── terra_parser.py
│   ├── cli.py
│   └── ...
├── shared/
│   └── openapi-types/           # TS types from backend OpenAPI
├── infrastructure/
│   ├── docker-compose.yml       # Local dev stack
│   ├── docker-compose.prod.yml
│   └── terraform/               # (later)
├── parked/                      # Deferred verticals
│   ├── substation/
│   ├── oil_gas/
│   └── agriculture/
├── prompts/                     # Versioned prompts for AI agents
├── docs/
└── README.md
```

## Data Model

The schema is in `backend/app/db/models.py` (source of truth). The ER diagram below mirrors that file — if they diverge, the code wins and this diagram should be regenerated.

```mermaid
erDiagram
    ORGANIZATION ||--o{ USER : has
    ORGANIZATION ||--o{ SITE : owns
    ORGANIZATION ||--o{ FEEDBACK_SUBMISSION : receives
    USER ||--o{ FEEDBACK_SUBMISSION : submits
    USER ||--o{ DEFECT : acknowledges
    USER ||--o{ REPORT : generates
    SITE ||--o{ ASSET : contains
    SITE ||--o{ INSPECTION : has
    ASSET ||--o{ ASSET : parent_of
    ASSET ||--o{ DEFECT : affects
    ASSET ||--o{ INVERTER_READING : produces
    INSPECTION ||--o{ DEFECT : detects
    INSPECTION ||--o{ REPORT : produces
    DEFECT_TYPE ||--o{ DEFECT : classifies

    ORGANIZATION {
        uuid id PK
        string name
        string slug UK
        string logo_url
        jsonb settings
        timestamp created_at
        timestamp updated_at
    }
    USER {
        uuid id PK
        uuid organization_id FK
        string clerk_user_id UK
        string email
        string full_name
        enum role
        timestamp created_at
        timestamp updated_at
    }
    SITE {
        uuid id PK
        uuid organization_id FK
        string name
        enum vertical
        string location_text
        geometry centroid
        geometry boundary
        float capacity_mw
        timestamp commissioned_date
        int module_count
        int module_wp
        jsonb settings
        timestamp created_at
        timestamp updated_at
    }
    ASSET {
        uuid id PK
        uuid site_id FK
        uuid parent_id FK
        string external_id
        enum asset_type
        string name
        geometry geometry
        jsonb metadata
        timestamp created_at
        timestamp updated_at
    }
    INSPECTION {
        uuid id PK
        uuid site_id FK
        timestamp inspection_date
        enum status
        string pilot_name
        string drone_model
        string thermal_sensor
        string rgb_sensor
        float flight_altitude_m
        float gsd_cm
        float ambient_temp_c
        float irradiance_w_m2
        float wind_speed_ms
        string sky_conditions
        timestamp capture_start
        timestamp capture_end
        string orthomosaic_thermal_url
        string orthomosaic_rgb_url
        string raw_imagery_url
        jsonb processing_log
        timestamp created_at
        timestamp updated_at
    }
    DEFECT_TYPE {
        uuid id PK
        enum vertical
        string code
        string display_name
        string iec_reference
        text description
        int default_severity
    }
    DEFECT {
        uuid id PK
        uuid inspection_id FK
        uuid asset_id FK
        uuid defect_type_id FK
        int severity
        enum status
        geometry location
        float delta_temp_c
        int affected_module_count
        string thermal_image_url
        string rgb_image_url
        float estimated_power_loss_kw
        float estimated_annual_loss_usd
        float confidence
        text recommended_action
        jsonb correlation_notes
        text notes
        timestamp acknowledged_at
        uuid acknowledged_by FK
        timestamp resolved_at
        timestamp created_at
        timestamp updated_at
    }
    INVERTER_READING {
        bigint id PK
        uuid asset_id FK
        datetime timestamp
        float kw_output
        float expected_kw
        float irradiance_w_m2
        float ambient_temp_c
        string source
    }
    REPORT {
        uuid id PK
        uuid inspection_id FK
        int version
        string pdf_url
        uuid generated_by FK
        string template_version
        timestamp created_at
        timestamp updated_at
    }
    FEEDBACK_SUBMISSION {
        uuid id PK
        uuid user_id FK
        uuid organization_id FK
        text message
        jsonb context
        timestamp created_at
        timestamp updated_at
    }
```

**Diagram notes (things the ERD can't show):**

- All `geometry` columns use SRID 4326 (WGS84). `SITE.centroid` is POINT, `SITE.boundary` is POLYGON, `ASSET.geometry` is generic GEOMETRY (point/line/polygon depending on asset type), `DEFECT.location` is POINT.
- Enum value sets:
  - `USER.role` → `admin | analyst | viewer | field_tech`
  - `SITE.vertical`, `DEFECT_TYPE.vertical` → `solar | substation | oil_gas | agriculture`
  - `ASSET.asset_type` → `inverter | combiner | string | module | tracker_row | transformer | switchgear | bushing | other`
  - `INSPECTION.status` → `draft | processing | processed | reviewed | delivered | failed`
  - `DEFECT.status` → `new | acknowledged | work_ordered | in_progress | resolved | dismissed`
- `DEFECT.severity` is an `int` 1–5, not an enum (intentional — allows range queries).
- `DEFECT.asset_id` is nullable: defects can be detected before they're geo-matched to an asset.
- **Multi-tenancy join chain.** `DEFECT`, `INSPECTION`, `INVERTER_READING`, `REPORT`, and `ASSET` do not carry `organization_id` directly. Tenancy is enforced by joining up to `SITE.organization_id` (or `USER.organization_id` for `FEEDBACK_SUBMISSION`). The middleware injects the requesting user's org; services must include the join filter in every query that returns customer data.
- `INVERTER_READING` is append-only (no `updated_at`) and uses a `bigint` autoincrement PK rather than UUID — chosen for time-series write volume and index size.
- Unique constraints: `(SITE.id, ASSET.external_id)` so the customer's own asset IDs are unique within a site; `(DEFECT_TYPE.vertical, code)` so the taxonomy is unique per vertical.

### Organizations
Customer accounts (multi-tenant root). Hold settings (kwh_price, sun_hours, replacement costs) used in financial calculations.

### Users
Belong to one organization. Roles: `admin`, `analyst`, `viewer`, `field_tech`. Authentication delegated to Clerk; we store `clerk_user_id` and metadata.

### Sites
Belong to one organization. Have a vertical type (solar/substation/oilgas/agriculture), geo boundary (PostGIS POLYGON), capacity, module count, and per-site settings overrides.

### Assets
Hierarchical (`parent_id` self-reference). For solar: Inverter → Combiner → String → Module. For substation: Transformer → Bushing, etc. Geometry stored as generic PostGIS Geometry. External ID field stores the customer's own identifier (e.g., `INV4-CB12-S7-M18`).

### DefectTypes
Taxonomy table. Each type is scoped to a vertical and references IEC standards where applicable. Seeded for solar via Alembic migration 0002.

### Inspections
A single flight/capture event for a site. Stores pilot, drone, sensor specs, weather conditions, orthomosaic S3 URLs, processing status.

### Defects
Belong to one inspection, FK to an asset (nullable — defects can be unmapped initially), FK to a defect type. Carry severity (1–5), status, location (PostGIS POINT), thermal/RGB image URLs, estimated power loss and dollar impact, recommended action text.

### InverterReadings
Time-series production data, FK to an inverter or string asset. Used by the correlation rules engine.

### Reports
Immutable PDF artifacts generated per inspection. Versioned. Point to S3 URLs.

### FeedbackSubmissions
In-app feedback collection.

## API Surface

All endpoints prefixed `/api/v1/`. OpenAPI auto-generated at `/docs`.

### Auth
- All endpoints (except health) require `Authorization: Bearer <Clerk JWT>`
- Middleware extracts user + org and injects into request context
- Queries are scoped to the user's org at the service layer

### Resources

```
GET    /api/v1/organizations/me
PATCH  /api/v1/organizations/me

GET    /api/v1/sites
POST   /api/v1/sites
GET    /api/v1/sites/{id}
PATCH  /api/v1/sites/{id}
DELETE /api/v1/sites/{id}

GET    /api/v1/sites/{site_id}/assets
POST   /api/v1/sites/{site_id}/assets
GET    /api/v1/assets/{id}
PATCH  /api/v1/assets/{id}
POST   /api/v1/sites/{site_id}/assets/bulk-import

GET    /api/v1/sites/{site_id}/inspections
POST   /api/v1/sites/{site_id}/inspections
GET    /api/v1/inspections/{id}
PATCH  /api/v1/inspections/{id}
POST   /api/v1/inspections/{id}/ingest      # Trigger Terra output ingestion
POST   /api/v1/inspections/{id}/process     # Trigger defect detection
POST   /api/v1/inspections/{id}/correlate   # Run correlation rules

GET    /api/v1/inspections/{id}/defects
GET    /api/v1/defects/{id}
PATCH  /api/v1/defects/{id}                 # Update status, notes
POST   /api/v1/defects/bulk-update          # Bulk acknowledge, etc.

POST   /api/v1/sites/{site_id}/inverter-data   # CSV upload
GET    /api/v1/sites/{site_id}/correlation     # Correlation results

POST   /api/v1/inspections/{id}/reports        # Generate report
GET    /api/v1/inspections/{id}/reports
GET    /api/v1/reports/{id}

GET    /api/v1/dashboard/portfolio             # Asset manager home

POST   /api/v1/feedback
```

## Conventions

### Python
- Black + Ruff (config in `pyproject.toml`)
- Type hints required on all function signatures
- `async def` by default for routes and services
- `snake_case` for everything
- Pydantic v2 models for request/response
- Structlog with correlation IDs

### TypeScript
- Strict mode, no `any`
- `camelCase` for variables/functions, `PascalCase` for components/types
- Functional components, hooks pattern
- TanStack Query for all server state
- Component file = component name (`SiteDetail.tsx` exports `SiteDetail`)

### Errors
Backend returns structured errors:
```json
{
  "error": {
    "code": "DEFECT_NOT_FOUND",
    "message": "Defect not found",
    "details": { "id": "abc..." }
  }
}
```

### Testing
- Backend: pytest + httpx, ≥70% coverage on routes/services
- Frontend: vitest for units, Playwright for E2E (later)
- Test fixtures in `backend/tests/fixtures/` (commit small samples)

### Secrets
- `.env.example` files committed, `.env` files never
- Production: AWS Secrets Manager
- Never log secrets, even in debug

## Deployment

### Local
`docker-compose up -d` brings up Postgres+PostGIS, MinIO, backend, frontend.

### Production
- Frontend: Vercel auto-deploy from `main`
- Backend: GitHub Actions → ECR → ECS Fargate
- DB: RDS Postgres 15 with PostGIS extension
- Migrations: manually run post-deploy
- ML inference: dedicated EC2 g5.xlarge

### Branching
- `main` is always deployable
- Feature branches: `feature/short-description`
- Bug fixes: `fix/short-description`
- PRs required to merge to `main`

## Security Posture (v1)

- All traffic HTTPS
- Postgres encrypted at rest, TLS in transit
- S3 buckets private, signed URLs with short TTL for customer access
- Imagery isolated by org prefix (`s3://bucket/orgs/{org_id}/...`)
- No PII beyond name/email
- Multi-tenancy enforced in query layer
- JWT verified on every request
- Rate limiting via API Gateway (or middleware) — TODO post-v1
- SOC 2: deferred until enterprise contract requires it

## Key Architectural Decisions

### Why Postgres + PostGIS over a dedicated GIS database?
Defect counts max out at 100K–1M per site. PostGIS handles this fine and lets us keep one database. If we ever need to scale beyond, the spatial indexes migrate cleanly.

### Why DJI Terra for v1 ML instead of building our own?
Terra is good enough for v1 and saves 3–6 months. Custom models come in v2 once we have accumulated labeled data. The ingestion layer abstracts Terra so swapping is contained.

### Why rule-based correlation, not ML?
Enterprise customers need to understand and audit findings. "The model said so" doesn't fly in O&M conversations. Rules can be inspected, adjusted, and explained.

### Why Clerk over Auth0 or Cognito?
Best DX, generous free tier, modern primitives (organizations built-in), works seamlessly with Next.js.

### Why server-side PDF generation?
Client-side PDF is brittle and security-sensitive. Server-side WeasyPrint produces print-quality output and runs in the same environment as data fetching.

### Why one Postgres instance instead of per-tenant DBs?
Operational simplicity at our scale. Row-level isolation via `organization_id` is sufficient until we have a customer requiring data residency or compliance-driven isolation. Then we revisit.

## Open Questions / TODO

- Background job framework: Arq vs Celery vs RQ — defer until first long-running task ships
- ML model registry: W&B Artifacts vs MLflow vs roll-our-own — defer until v2 custom models
- Multi-region: not needed for v1
- Audit logging: thin version in v1, expand if enterprise customer asks
- CMMS integrations (Maximo, ServiceMax): customer-driven, not pre-built
