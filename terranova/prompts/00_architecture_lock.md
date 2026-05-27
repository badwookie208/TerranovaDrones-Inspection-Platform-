# Prompt 00 — Architecture Lock

**When to run:** First thing, before any code is generated.
**Purpose:** Lock the architecture so all subsequent agent work converges.

---

You are helping me build Terranova, a drone inspection platform. Solar is the v1 vertical; substation, oil & gas, and agriculture are parked for later but the data model should be generic enough to support them eventually without rewrites.

I need you to produce an architecture document (ARCHITECTURE.md) that locks in:

1. Database schema (Postgres + PostGIS) with these entities:
   - Organizations (customers)
   - Users (belong to orgs, roles: admin, analyst, viewer, field_tech)
   - Sites (belong to orgs, have geolocation, type: solar/substation/oilgas/ag, capacity_mw nullable)
   - Assets (belong to sites, hierarchical parent_id, type-specific, e.g., inverter > combiner > string > module for solar)
   - Inspections (belong to sites, have date, status, drone, pilot, weather conditions)
   - DefectTypes (taxonomy table, vertical-specific, mapped to IEC 62446-3 for solar)
   - Defects (belong to inspections, FK to asset, FK to defect_type, severity 1-5, geolocation, thermal_image_url, rgb_image_url, estimated_power_loss_kw, estimated_annual_loss_usd, status: new/acknowledged/work_ordered/resolved)
   - InverterReadings (belong to assets where type=inverter or string, time-series, kw_output, expected_kw, delta_pct)
   - Reports (belong to inspections, generated PDFs, version history)

2. API surface (FastAPI, REST + OpenAPI):
   - Auth endpoints (delegated to Clerk, just verify JWT)
   - CRUD for sites, assets, inspections, defects
   - Bulk endpoints for defect operations (acknowledge_many, export_many)
   - Inspection processing endpoints (upload Terra output, trigger ingestion)
   - Reporting endpoints (generate PDF, list reports)
   - Analytics endpoints (portfolio summary, financial impact rollups)

3. Folder structure for the monorepo:
   - /backend (Python, FastAPI, SQLAlchemy, Alembic, async)
   - /frontend (Next.js App Router, TypeScript, shadcn/ui, Tailwind, Mapbox GL)
   - /ml (model training/inference, separate from backend, called via internal HTTP)
   - /ingestion (scripts and workers for Terra output processing)
   - /shared (TypeScript types generated from OpenAPI spec)
   - /infrastructure (Docker, docker-compose for dev, eventual Terraform for prod)

4. Conventions:
   - Naming: snake_case for Python and DB, camelCase for TypeScript
   - Errors: structured error responses with code + message + details
   - Logging: structlog in Python, with correlation IDs
   - Testing: pytest + httpx for backend, vitest + Playwright for frontend
   - Secrets: .env.local for dev, never committed; production via cloud secrets manager
   - Git: feature branches, PR-based, no direct commits to main

5. Deployment target: AWS. Backend on ECS Fargate, frontend on Vercel, Postgres on RDS, ML inference on a g5.xlarge EC2 instance (later: SageMaker), S3 for imagery.

Do not write any code yet. Produce only ARCHITECTURE.md. Ask me clarifying questions before writing if anything is ambiguous.

## Acceptance criteria
- ARCHITECTURE.md exists at /docs/ARCHITECTURE.md
- Schema diagrams included (ASCII or Mermaid)
- API surface enumerated with endpoint paths and methods
- All clarifying questions answered before proceeding to Prompt 01
