# Runbook — first deploy to Render

**Audience:** founder, doing the first prod deploy.
**Time estimate:** 60–90 min wall clock for the first deploy (most of
it waiting for builds + creating external accounts). Subsequent
deploys are git-push-and-walk-away.
**Prerequisites:** decisions checklist below filled in BEFORE you
start; PR with `render.yaml` + this runbook + backend `Dockerfile`
already merged to main.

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

### 1c. Clerk prod application

- https://dashboard.clerk.com → new application → name it
  "TerranovaDrones" (separate from any dev app)
- Settings → API Keys → copy publishable key + secret key
- Settings → Webhooks → add endpoint
  `https://terranova-backend.onrender.com/api/v1/clerk/webhook`
  (URL won't exist yet — set this AFTER Render deploy lands; we'll
  come back here in Phase 4)
- Settings → JWT Templates → use the default; note the issuer URL
  (will be `CLERK_ISSUER`) and JWKS URL (`CLERK_JWKS_URL`)

### 1d. AWS S3 bucket for backups

- Create an S3 bucket (e.g. `terranova-prod-backups-<random>`) in
  your chosen region
- Bucket settings: block all public access ON (backups are private)
- Lifecycle policy (optional): transition to Glacier after 90 days
  to save cost
- IAM user with policy granting `s3:PutObject`, `s3:GetObject`,
  `s3:ListBucket` on this bucket only. Generate access key + secret.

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

- Render → backend service → Shell → run:
  ```python
  python -c "import sentry_sdk; sentry_sdk.capture_message('A5 smoke test', level='info')"
  ```
- Open Sentry dashboard → the test event should land within ~30s
- If it doesn't: check `SENTRY_DSN` is set correctly + DSN is for
  the right Sentry project + your network can reach `sentry.io`

## Phase 4 — Wire the Clerk webhook

The webhook endpoint depends on the live backend URL, so this
happens AFTER Phase 2.

- Clerk dashboard → Webhooks → the endpoint you stubbed in 1c
- URL: `https://terranova-backend.onrender.com/api/v1/clerk/webhook`
- Events to subscribe to: `organization.created`,
  `organization.updated`, `organizationMembership.created`,
  `organizationMembership.updated`, `organizationMembership.deleted`,
  `user.created`, `user.updated`, `user.deleted`
- Save → Clerk gives you a signing secret
- Render → backend service → Settings → Environment → set
  `CLERK_WEBHOOK_SIGNING_SECRET` to that value; Render redeploys
- Verify: trigger a test webhook from the Clerk dashboard; backend
  logs should show the event with `clerk_webhook_signature_verified`

## Phase 5 — Wire backup secrets (for #171's weekly job)

The weekly backup workflow lives in
`.github/workflows/weekly-backup.yml` and is cron-only — it won't
run on push but the secrets need to be set before the first Sunday
cron fires.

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

## Phase 7 — Post-deploy follow-on PRs (small, do over coming days)

These are filed in the project-state memo as small post-deploy work:

- **Rate-limit X-Forwarded-For switch** (~5 LOC; per #169 inline
  note + C9 memo). The current `get_remote_address` sees Render's
  proxy IP, not the real client. Swap to a key function that reads
  `X-Forwarded-For`'s first IP.
- **A4 — `/health` pings DB** (~30 LOC). Render's single
  `/health` probe; make it return 5xx if PG is unreachable.
- **Hide `/audit` nav by role** (~20 LOC backend + frontend).
  Per the #168 deferred decision — viewers see-then-403 today;
  fold a `/api/v1/users/me` endpoint + role-aware nav.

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
