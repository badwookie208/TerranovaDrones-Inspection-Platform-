# Runbook — first deploy to Render

**Audience:** founder, doing the first prod deploy.
**Time estimate:** 60–90 min wall clock for the first deploy (most of
it waiting for builds + creating external accounts). Subsequent
deploys are git-push-and-walk-away.
**Prerequisites:** decisions checklist below filled in BEFORE you
start; PR with `render.yaml` + this runbook + backend `Dockerfile`
already merged to main.

> **⚠ Read the "Lessons from the 2026-06-26 first prod deploy" section at
> the bottom of this runbook BEFORE you start.** The first prod deploy
> hit seven deploy-blockers; this runbook now bakes in the fixes but
> the lessons section explains the common landmines so you can
> recognize them faster.

## Decisions checklist (fill in before you start)

These are business decisions only you can make. Pin them here, then
work through the steps using your answers.

| Decision | Your answer | Notes |
| --- | --- | --- |
| Render account email | | Personal or new "TerranovaDrones" workspace? |
| Render region | | `oregon` (default), `frankfurt`, `singapore`. Match closest to first pilot customer. |
| Backend plan tier | `starter` ($7/mo, cold-starts) or `standard` ($25/mo, always-on) | `standard` recommended before pilot launch. |
| PG plan tier | `basic-256mb` ($7/mo) or `standard` ($20/mo) | `basic-256mb` fine pre-pilot; bump when row count > ~1M or sustained query latency > 100ms. |
| Custom domain | `*.onrender.com` (free) or `app.yourdomain.com` | Custom needs DNS access at your registrar. |
| Sentry org / project | | Free tier sufficient for pilot. |
| AWS account for backup S3 bucket | | Needs IAM user with `s3:PutObject` + `s3:GetObject` on the bucket. |
| S3 bucket name (for `BACKUP_S3_BUCKET` from #171) | | Globally unique; pick e.g. `terranova-prod-backups-<random>`. |
| MapBox account + access token | | Free tier ok. Needs read scopes for tilesets. |
| Clerk prod app | | Separate from any dev Clerk app you have. |
| PostHog (optional) | | Skip if you don't want analytics in pilot. |

## Phase 1 — External accounts (do these first; they unblock Phase 2)

These can be done in parallel; budget ~30 min.

### 1a. Render account

- Sign up at https://render.com if needed
- Add a payment method (required even for paid services; "starter"
  plans charge from minute 1)
- Note: if you're creating a new workspace for "TerranovaDrones",
  do that now — moving services between workspaces later is painful

### 1b. Sentry project

- https://sentry.io → new project → Python (FastAPI) for backend
- And a SECOND project — JavaScript (Next.js) for frontend
- Copy each project's DSN; you'll paste them as
  `SENTRY_DSN` (backend) and `NEXT_PUBLIC_SENTRY_DSN` (frontend)
- **`SENTRY_PROJECT` is the project SLUG, not the URL.** Look at the
  Sentry URL after you pick the project: `.../projects/<slug>/...`.
  The slug is just that one path segment (e.g. `python-fastapi` or
  `javascript-nextjs`). Pasting the full URL into the env var will
  break source-map upload during prod build with a confusing
  "Invalid value for project" error.
- For the build-time source-map upload (frontend Sentry), create an
  **Organization Auth Token** with scopes `org:read`, `project:read`,
  `project:releases`. That's `SENTRY_AUTH_TOKEN`. Also grab the org
  slug (from `sentry.io/organizations/<slug>/...`).

### 1c. Clerk prod application

- https://dashboard.clerk.com → new application → name it
  "TerranovaDrones" (separate from any dev app)
- Settings → API Keys → copy publishable key + secret key
- Settings → Webhooks → add endpoint
  `https://terranova-backend.onrender.com/api/v1/clerk/webhook`
  (URL won't exist yet — set this AFTER Render deploy lands; we'll
  come back here in Phase 4 to fix the URL if Render added a suffix)
- Settings → JWT Templates → use the default; note the issuer URL
  (will be `CLERK_ISSUER`) and JWKS URL (`CLERK_JWKS_URL`)
- **`CLERK_ISSUER` must match the JWT's `iss` claim exactly — no
  trailing slash, no extra path.** The dashboard sometimes shows it
  with a trailing slash; strip it. If unsure, look at a live JWT in
  browser devtools after first sign-in: decode the middle segment as
  base64 and copy the `iss` value verbatim.
- **`CLERK_AUDIENCE` — leave UNSET (no env var, or empty string).**
  Clerk's default JWT template doesn't include an `aud` claim, so any
  value you set here causes the backend's `verify_aud=True` to fail
  validation. Setting it works only if you customize the JWT template
  to emit a matching `aud`.

### 1d. AWS S3 buckets (TWO: backups + app storage)

You need **two** buckets — one private for `pg_dump` weekly backups,
one with bucket-policy public-read for app storage (report PDFs and
defect photos served via signed/public URLs to the frontend).

**Backup bucket (private):**
- Create an S3 bucket (e.g. `terranova-prod-backups-<random>`) in
  your chosen region
- Bucket settings: block all public access ON (backups are private)
- Lifecycle policy (optional): transition to Glacier after 90 days
  to save cost

**Storage bucket (object-read public):**
- Create a SECOND S3 bucket (e.g. `terranova-prod-storage-<random>`)
- Settings: block all public access **OFF** (uncheck the master + the
  4 sub-options); acknowledge the warning
- Bucket policy → add:
  ```json
  {"Version":"2012-10-17","Statement":[{"Sid":"PublicReadObjects",
   "Effect":"Allow","Principal":"*","Action":"s3:GetObject",
   "Resource":"arn:aws:s3:::YOUR-STORAGE-BUCKET/*"}]}
  ```

**IAM user** for both buckets — policy:
```json
{"Version":"2012-10-17","Statement":[{"Effect":"Allow",
 "Action":["s3:PutObject","s3:GetObject","s3:ListBucket","s3:DeleteObject"],
 "Resource":["arn:aws:s3:::YOUR-BACKUP-BUCKET",
             "arn:aws:s3:::YOUR-BACKUP-BUCKET/*",
             "arn:aws:s3:::YOUR-STORAGE-BUCKET",
             "arn:aws:s3:::YOUR-STORAGE-BUCKET/*"]}]}
```
Generate access key + secret. Same credentials work for both
buckets + Phase 5's GitHub backup workflow.

### 1e. MapBox token

- https://account.mapbox.com → access tokens → create one with scope
  `styles:tiles`, `vision:read` (or just the default public scopes)
- Copy the token; you'll set `NEXT_PUBLIC_MAPBOX_TOKEN` to it

## Phase 2 — Render Blueprint provisioning

### 2a. Connect the repo

- Render dashboard → **New** → **Blueprint**
- Connect your GitHub account if not done; authorize the repo
- Pick this repo; Render reads `render.yaml` from main; you'll see
  it propose 2 services + 1 database

### 2b. Provision

- Confirm the proposed services (you can override plan tiers here)
- Render asks for the `sync: false` env vars one by one. Have your
  Phase 1 outputs ready. The order is approximately:
  - Backend env block: Sentry DSN, Clerk issuer + JWKS URL +
    audience, Clerk webhook secret (paste a temporary value; we'll
    finalize in Phase 4), `CORS_ORIGINS` (set to
    `https://terranova-frontend.onrender.com` for now), S3 creds,
    SMTP (leave blank for pilot; logs-to-stdout is fine)
  - Frontend env block: `NEXT_PUBLIC_API_BASE_URL` set to
    `https://terranova-backend.onrender.com`, Clerk publishable +
    secret keys, MapBox token, Sentry DSN
- Click **Apply** — Render starts building both services + the DB.
  First build takes ~5–10 min (Docker image build + Node install).

### 2c. Watch the logs

- Backend service → Logs → look for the lifespan startup line:
  `{"event": "startup", "env": "prod", ...}` and then
  `{"event": "taxonomy_validated", "code_count": ...}`
- If startup fails, the most common cause is a missing env var —
  the error message names it; go back to Settings → Environment.
- Migrations run via `preDeployCommand: alembic upgrade head` —
  watch the deploy log for the migration lines. A failed migration
  blocks the deploy (this is the desired behavior).

## Phase 3 — Smoke tests

After both services show "Live":

### 3a. Backend health

```bash
curl https://terranova-backend.onrender.com/health
# expect: {"status":"ok"}
```

### 3b. Frontend loads

- Open `https://terranova-frontend.onrender.com` in a browser
- Sign-in page should render (Clerk SSO buttons visible)
- Confirm no 4xx / 5xx in browser devtools network tab

### 3c. Audit log middleware fires

- Sign in (Clerk → choose any sign-in method, complete the org
  provisioning Clerk webhook flow — see Phase 4 first if webhook
  isn't wired yet)
- Create a site via the dashboard
- Run `tnv saas-audit tail --n 5` with `TERRANOVA_API_URL` +
  `TERRANOVA_API_TOKEN` env vars set to the prod URL + your real
  Clerk JWT
- Expect one row showing your `POST /api/v1/sites` action

### 3d. A5 — verify Sentry actually receives events

- Render → backend service → Shell → run (all one line; type
  directly because paste-mode mangles in Render's web shell):
  ```python
  python -c "from app.core.sentry import init_sentry; init_sentry(); import sentry_sdk; sentry_sdk.capture_message('A5 smoke test', level='info'); sentry_sdk.flush(timeout=5); print('sent')"
  ```
  You should see `sentry_initialized env=prod` then `sent`.
- Open Sentry dashboard → backend project (the Python/FastAPI one)
  → Issues → the test event should land within ~30s with level
  "info" (you may need to flip the level filter to include Info).
- **CRITICAL**: `sentry_sdk.capture_message` is a silent no-op when
  the SDK isn't initialized. The running uvicorn process inits
  Sentry at startup via `app.main`, but `python -c "..."` in the
  Render shell is a SEPARATE process — you MUST call
  `init_sentry()` explicitly OR you'll see "sent" with nothing
  arriving. Also `flush()` is required because the SDK sends in a
  background thread; without flush the process exits before the
  send completes.
- If still nothing arrives: check `SENTRY_DSN` is set correctly + DSN
  is for the right Sentry project + your network can reach
  `sentry.io`.

## Phase 4 — Wire the Clerk webhook

The webhook endpoint depends on the live backend URL, so this
happens AFTER Phase 2.

- **Confirm the actual backend URL first.** Render → backend service
  → top of the page shows the canonical URL. If a previous service
  used the bare `terranova-backend.onrender.com` name, Render adds a
  random suffix (e.g. `terranova-backend-bbqs.onrender.com`). The
  webhook URL must match what's live.
- Clerk dashboard → Webhooks → the endpoint you stubbed in 1c (edit
  it if the suffix changed since you stubbed it)
- URL: `https://terranova-backend-<suffix>.onrender.com/api/v1/clerk/webhook`
- Events to subscribe to: `organization.created`,
  `organization.updated`, `organizationMembership.created`,
  `organizationMembership.updated`, `organizationMembership.deleted`,
  `user.created`, `user.updated`, `user.deleted`
- Save → Clerk gives you a signing secret
- Render → backend service → Settings → Environment → set
  `CLERK_WEBHOOK_SIGNING_SECRET` to that value; Render redeploys
- Verify: trigger a test webhook from the Clerk dashboard; backend
  logs should show the event with `clerk_webhook_signature_verified`
- **CAVEAT — first sign-up must also create an org.** A
  `user.created` webhook without a corresponding org+membership
  silently no-ops (the backend handler skips upserting because there's
  no org to attach the user to). Either: (a) complete Clerk's org
  creation flow during sign-up, OR (b) after sign-up, go to Clerk
  dashboard → Organizations → create one + add yourself as admin
  (that fires `organization.created` + `organizationMembership.created`
  which provisions the user). Symptom of the bug: frontend signs in
  but shows "User not provisioned" on any /api/v1 call.

## Phase 5 — Wire backup secrets (for #171's weekly job)

The weekly backup workflow lives in
`.github/workflows/weekly-backup.yml` and is cron-only — it won't
run on push but the secrets need to be set before the first Sunday
cron fires.

- **First: allow external traffic to PG.** Render's managed PG
  defaults `ipAllowList: []` (block all external). GitHub Actions
  runners use a huge rotating IP range. Easiest path: Render →
  `terranova-postgres` → Networking (or Settings → External
  Connections) → Add Source → CIDR `0.0.0.0/0` → save. DB password
  is still required; allowlist is defense-in-depth.
- GitHub → repo → Settings → Secrets and variables → Actions
- Add (each as a Repository secret):
  - `BACKUP_DATABASE_URL` — copy from Render's PG service
    "External Database URL" (NOT the internal one; GitHub Actions
    runner is outside Render's network)
  - `BACKUP_S3_BUCKET` — the bucket from Phase 1d
  - `AWS_ACCESS_KEY_ID` — IAM user from 1d
  - `AWS_SECRET_ACCESS_KEY` — same
  - `AWS_DEFAULT_REGION` — same region as the bucket
- Trigger a manual test run: Actions tab → `weekly-backup` → Run
  workflow. Should complete in ~30s and put one `terranova-*.sql.gz`
  in S3.

## Phase 6 — Custom domain (optional, can defer)

- Render → backend service → Settings → Custom Domains → add e.g.
  `api.yourdomain.com`
- Render shows the DNS record you need to add at your registrar
  (typically a CNAME pointing at `terranova-backend.onrender.com`)
- Add the CNAME; wait for propagation (~5–60 min)
- Render auto-provisions a Let's Encrypt cert
- Update frontend's `NEXT_PUBLIC_API_BASE_URL` to the new domain
- Same flow for `app.yourdomain.com` → frontend service

## Phase 7 — Post-deploy follow-on PRs

These shipped well before the first prod deploy, but were originally
listed here as planned post-deploy work. Kept for the historical
record:

- ✅ **Rate-limit X-Forwarded-For switch** — shipped at #174
- ✅ **A4 — `/health` pings DB** — shipped at #173
- ✅ **Hide `/audit` nav by role** — shipped at #176

## What this runbook does NOT cover

- Staging environment (single-env pilot; add `terranova-staging-*`
  services later if needed)
- Database migrations rollback strategy beyond `alembic downgrade
  -1` — for pilot, the restore-from-backup runbook (#171) is the
  recovery path
- Render's autoscaling — single-instance per service for pilot
- Multi-region failover — single-region per C9 decision
- Load testing — Tier-B deferred item

## Cross-references

- `docs/scoping/c9-hosting-target-2026-06-23.md` — the Render
  decision + rationale + accepted caveats
- `render.yaml` — the blueprint Render reads
- `terranova/backend/Dockerfile` — prod image
- `docs/operator/runbooks/restore-from-backup.md` — DR procedure
  (companion to this deploy runbook)
- `.github/workflows/weekly-backup.yml` — the cron job for Phase 5

## Lessons from the 2026-06-26 first prod deploy

The first prod deploy hit seven distinct deploy-blockers across the
backend, the migration system, and the frontend build. All are fixed
in main — but the patterns recur in similar projects, so know what
to look for:

1. **`python:3.13-slim` base image drift** (#196). The bare slim
   tag silently moved from Debian bookworm to trixie; the
   bookworm-era package name `libgdk-pixbuf2.0-0` doesn't exist in
   trixie. **Lesson**: pin Dockerfile base tags to a Debian release
   explicitly (`python:3.13-slim-bookworm`), not the floating `slim`
   tag. Already done in `terranova/backend/Dockerfile`.

2. **Render's `DATABASE_URL` is `postgresql://...`, not
   `postgresql+asyncpg://...`** (#197). `create_async_engine` reads
   bare `postgresql://` as the default psycopg2 driver, which isn't
   installed. **Lesson**: any app reading `DATABASE_URL` from Render
   should normalize the scheme to `+asyncpg` (or whatever async
   driver it uses) via a Pydantic field_validator. Already done in
   `app/core/config.py`.

3. **`next build` runs ESLint by default; CI doesn't** (#198). The
   repo had `// eslint-disable-next-line @typescript-eslint/no-explicit-any`
   comments referencing a rule the project's ESLint config didn't
   actually register. CI Playwright only ran `next dev`, never
   `next build` — so the gap first showed up at prod deploy time.
   **Lesson**: either add `next build` to CI or carry
   `eslint: { ignoreDuringBuilds: true }` in `next.config.mjs`. The
   project chose the latter as the pragmatic unblock; a proper fix
   (registering @typescript-eslint/eslint-plugin) is tracked
   separately.

4. **SQLAlchemy auto-creates referenced enums during `create_table`
   even if you've already explicitly called `.create()` on them**
   (#199, #200, #202, #203). This was the gnarliest one — migration
   0001 looked sane but created every enum twice in one transaction.
   **Lesson**: always pass `create_type=False` to `sa.Enum(...)` in
   alembic migrations when you also explicitly call `.create()`.
   Already done in `0001_initial.py`.

5. **`SENTRY_PROJECT` is the slug, not the URL** (Phase 1b in this
   runbook). Pasting the full Sentry UI URL breaks the build with a
   confusing "Invalid value for project" error during source-map
   upload. **Lesson**: documented above; the env-var description in
   `render.yaml` should also be tightened to say "slug only".

6. **Clerk's default JWT template has no `aud` claim, so
   `CLERK_AUDIENCE` must be UNSET on the backend** (Phase 1c).
   Setting it to anything causes 401 "Invalid token". **Lesson**:
   documented above. If you customize the JWT template to emit an
   `aud`, then and only then set the env var.

7. **`CLERK_ISSUER` must match the JWT's `iss` claim exactly** (Phase
   1c). Trailing slashes or extra subdomain parts break validation
   with 401 "jwt_decode_failed: Invalid issuer". **Lesson**: copy
   from a live JWT (decode the middle base64 segment), not from
   Clerk's dashboard display.

Beyond the seven deploy-blockers:

- **Render appends a random suffix to subdomain names that were
  previously claimed** (e.g. you delete-and-recreate a service named
  `terranova-backend` and Render gives you `terranova-backend-bbqs`
  instead). After re-provisioning, ALWAYS confirm the canonical URL
  on each service's page before pasting it into Clerk webhooks,
  frontend `NEXT_PUBLIC_API_BASE_URL`, CORS origins, etc.

- **Render's managed PG defaults to `ipAllowList: []` (block all
  external)**. GitHub Actions for backup needs `0.0.0.0/0` or the
  specific GitHub Actions IP ranges. Documented in Phase 5 above.

- **Clerk webhooks fire in non-deterministic order**, so the backend
  handler must tolerate `user.created` arriving before
  `organization.created`. The current handler returns None (skips
  upsert) if no org exists — operationally that means the user must
  belong to an org. Documented in Phase 4 above.

- **Clerk JWTs expire in 60 seconds**. If you're doing ad-hoc curl
  against the backend, grab a fresh token from browser devtools
  Network tab → request to backend → Authorization header — then
  POST within ~30 seconds. After that, grab a new one.

- **The `/sites` page's "New site" button was a UI stub before
  PR #204**. If your version of the frontend doesn't have that PR
  merged, you can still create sites by POSTing to
  `/api/v1/sites` directly with the JWT — but the UI flow won't
  work.
