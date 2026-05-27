# Local Development Setup

## Prerequisites

- **Docker Desktop** (or OrbStack on Mac) — 4GB+ RAM allocated
- **Git**
- **Node.js 20+** (only if running frontend outside Docker)
- **Python 3.11+** (only if running backend outside Docker)
- **AWS CLI** (only for production tasks)

Recommended editor: VS Code with extensions for Python, TypeScript, and Tailwind.

## First-Time Setup

```bash
# 1. Clone the repo
git clone https://github.com/terranova/terranova-inspection-platform.git
cd terranova-inspection-platform

# 2. Copy environment files
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env.local
cp infrastructure/.env.example infrastructure/.env

# 3. Fill in required env vars (request from founder if not yet provided):
#    - CLERK_SECRET_KEY (backend/.env)
#    - NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY (frontend/.env.local)
#    - NEXT_PUBLIC_MAPBOX_TOKEN (frontend/.env.local)
#    - SENTRY_DSN (optional for local)

# 4. Start the stack
docker-compose up -d

# 5. Wait for services to be healthy (~30 seconds first time)
docker-compose ps

# 6. Run migrations
docker-compose exec backend alembic upgrade head

# 7. Seed dev data
docker-compose exec backend python -m app.scripts.seed_dev

# 8. Open
open http://localhost:3000        # frontend
open http://localhost:8000/docs   # API (Swagger)
open http://localhost:9001        # MinIO console (admin/password)
```

## What's Running

- `frontend` — Next.js on port 3000
- `backend` — FastAPI on port 8000
- `db` — Postgres+PostGIS on port 5432
- `minio` — S3-compatible storage on ports 9000 (API) / 9001 (console)
- `ml` — Inference service on port 8001 (stub initially)

## Common Tasks

### Reset the database
```bash
docker-compose down -v          # destroys volumes
docker-compose up -d
docker-compose exec backend alembic upgrade head
docker-compose exec backend python -m app.scripts.seed_dev
```

### Create a new migration
```bash
docker-compose exec backend alembic revision --autogenerate -m "add foo to bar"
# Review the generated file in backend/alembic/versions/
docker-compose exec backend alembic upgrade head
```

### Run backend tests
```bash
docker-compose exec backend pytest
docker-compose exec backend pytest --cov=app --cov-report=term-missing
```

### Run frontend tests
```bash
docker-compose exec frontend npm run test
docker-compose exec frontend npm run test:e2e   # Playwright (once configured)
```

### Regenerate TypeScript types from OpenAPI
```bash
# With backend running:
cd frontend
npm run gen:types
```

### Format and lint
```bash
# Backend
docker-compose exec backend ruff check . --fix
docker-compose exec backend black .

# Frontend
docker-compose exec frontend npm run lint
docker-compose exec frontend npm run format
```

### Tail logs
```bash
docker-compose logs -f backend
docker-compose logs -f frontend
```

### Shell into a container
```bash
docker-compose exec backend bash
docker-compose exec db psql -U terranova -d terranova
```

## Troubleshooting

### "Port 5432 already in use"
You have a local Postgres running. Either stop it (`brew services stop postgresql`) or change the host-side port mapping in `docker-compose.yml`.

### "PostGIS extension not found"
The base Postgres image must include PostGIS. Check `docker-compose.yml` uses `postgis/postgis:15-3.4` or similar, not plain `postgres:15`.

### "Mapbox map renders blank"
Check `NEXT_PUBLIC_MAPBOX_TOKEN` is set in `frontend/.env.local` and starts with `pk.`. Restart the frontend container after changing env vars.

### "Clerk: invalid JWT"
Check that both `CLERK_SECRET_KEY` (backend) and `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` (frontend) are from the **same** Clerk application. Easy mistake when juggling dev/staging keys.

### "alembic upgrade head" hangs
Probably a long-running query lock from a previous run. Restart Postgres:
```bash
docker-compose restart db
docker-compose exec backend alembic upgrade head
```

### Apple Silicon (M1/M2/M3) build slowness
Some Python wheels (especially geospatial: GDAL, rasterio) lack ARM64 wheels and build from source. Options:
1. Use the prebuilt `osgeo/gdal` base image (see `backend/Dockerfile`)
2. Use `--platform linux/amd64` in `docker-compose.yml` (slower, but compatible)
3. Run the backend natively in a venv and use Docker only for DB/MinIO

### Frontend hot-reload not working
Inside Docker, file watching can fail on macOS. Add to `frontend/next.config.js`:
```js
webpack: (config) => {
  config.watchOptions = { poll: 1000, aggregateTimeout: 300 };
  return config;
}
```

### "Cannot find module '@/components/ui/...'"
The shadcn components need to be generated:
```bash
docker-compose exec frontend npx shadcn-ui@latest add button card dialog sheet table toast tooltip
```

### Out of disk space (Docker)
```bash
docker system prune -a --volumes
```
Warning: removes all stopped containers, unused images, and volumes. Re-run setup after.

### Backend tests fail with "database does not exist"
The test runner needs a separate DB. The pytest fixture should create it; if not:
```bash
docker-compose exec db createdb -U terranova terranova_test
```

### Seed script fails
Check that migrations have run and the DB is empty. If you've manually inserted data, the seed may collide on unique constraints.

## Production Environment Variables

(Reference only — these go in AWS Secrets Manager, not in repo)

Backend:
- `DATABASE_URL` — Postgres connection string
- `CLERK_SECRET_KEY`
- `CLERK_PUBLISHABLE_KEY`
- `AWS_REGION`
- `S3_BUCKET_NAME`
- `S3_ACCESS_KEY_ID`
- `S3_SECRET_ACCESS_KEY`
- `SENTRY_DSN`
- `LOG_LEVEL` (info/debug)
- `ENVIRONMENT` (production/staging)

Frontend (Vercel):
- `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY`
- `CLERK_SECRET_KEY`
- `NEXT_PUBLIC_API_URL`
- `NEXT_PUBLIC_MAPBOX_TOKEN`
- `NEXT_PUBLIC_POSTHOG_KEY`
- `NEXT_PUBLIC_SENTRY_DSN`

## Getting Help

- Code-level questions: comment on the PR or open a GitHub issue
- Architecture questions: check ARCHITECTURE.md first, then ping in Slack
- "How does this domain thing work" questions: check GLOSSARY.md, then ping
