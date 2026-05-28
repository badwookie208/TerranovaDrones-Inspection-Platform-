# Prompt 03 — Backend Foundation

**When to run:** After consolidation is complete.
**Purpose:** Build the backbone of the backend with the locked schema.

---

Build the backend foundation per ARCHITECTURE.md.

1. Initialize FastAPI project in /backend with:
   - SQLAlchemy 2.0 async + asyncpg
   - Alembic for migrations
   - Pydantic v2 models
   - structlog for logging
   - pytest + httpx for tests
   - Clerk SDK for JWT verification
   - python-dotenv for local secrets

2. Implement the Postgres schema from ARCHITECTURE.md as SQLAlchemy models in /backend/app/db/models.py (already provided in this repo — use as canonical) and Alembic migrations 0001_initial.py and 0002_seed_solar_defects.py (also provided).

3. Implement these endpoints with full CRUD, validation, and tests:
   - POST/GET /api/v1/organizations
   - POST/GET /api/v1/sites
   - POST/GET /api/v1/assets (with hierarchical query support)
   - POST/GET /api/v1/inspections
   - POST/GET /api/v1/defects (with filter by site, severity, status, date range)

4. Auth middleware that verifies Clerk JWT, extracts user, and scopes all queries to the user's organization.

5. Docker setup: Dockerfile + docker-compose.yml for backend + Postgres + PostGIS.

6. Seed script that creates a test org, user, and the 420MW site with placeholder assets.

## Acceptance criteria
- `docker-compose up` brings the stack up cleanly
- `pytest` runs and passes all tests with >80% coverage on routes
- `curl` examples in the README work end-to-end
- OpenAPI spec is generated at /docs

Don't move on until this is verifiable.
