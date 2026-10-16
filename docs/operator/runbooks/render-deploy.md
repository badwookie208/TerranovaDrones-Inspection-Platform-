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
| Backend plan tier | `starter` ($7/mo, cold-starts) or `standard` ($25/mo, always-on) | **Decided 2026-07-02 (#256):** backend + report worker `standard`, frontend `starter` — as declared in `render.yaml`. The report-render stress test peaks at 1.35 GB RSS, past a starter instance. |
| PG plan tier | `basic-256mb` ($7/mo) or `standard` ($20/mo) | `basic-256mb` fine pre-pilot; bump when row count > ~1M or sustained query latency > 100ms. |
| Custom domain | `*.onrender.com` (free) or `app.yourdomain.com` | **Done:** `api.terranovadronesplatform.com` (backend) + `app.terranovadronesplatform.com` (frontend). The bare `terranova-backend.onrender.com` is NOT ours — see Phase 4. |
| Sentry org / project | | Free tier sufficient for pilot. |
| AWS account for backup S3 bucket | | Needs IAM user with `s3:PutObject` + `s3:GetObject` + **`s3:ListBucket`** on the bucket (the policy in 1d has all three; `ListBucket` is what the post-upload size listing from #873 needs — without it the run exits 4). |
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
  `https://api.terranovadronesplatform.com/api/v1/clerk/webhook`
  (the backend's custom domain; on a fresh provision without the
  domain, use the service's canonical `*.onrender.com` URL from its
  page — NOT the bare `terranova-backend.onrender.com`, which is an
  unrelated service in Render's global namespace. Set this AFTER the
  deploy lands; Phase 4 confirms the URL.)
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

You need **two** buckets — one private for `pg_dump` weekly backups, one for
app storage where **only the org-logo prefix is public**.

> ### ⛔ THIS SECTION USED TO INSTRUCT A WHOLE-BUCKET PUBLIC READ. DO NOT DO THAT.
>
> Until 2026-08-12 it said "block all public access **OFF**" plus a policy
> granting `s3:GetObject` to `Principal:"*"` on `arn:aws:s3:::BUCKET/*`. That
> makes **every customer deliverable anonymously readable by anyone who has the
> URL** — and the object keys are deterministic, not random:
>
> ```
> sites/{site_id}/inspections/{inspection_id}/reports/{report_id}.pdf
> sites/{site_id}/inspections/{inspection_id}/orthomosaic_thermal.tif
> sites/{site_id}/inspections/{inspection_id}/defects/.../photos/{n}{ext}
> ```
>
> So one forwarded report link yields the site and inspection UUIDs, and the
> full-resolution thermal and RGB orthomosaics of that flight are then fetchable
> by stripping the tail. For a substation site that is **CEII / BCSI**.
> Deactivating a user, deleting an org or ending a contract revokes **nothing** —
> there is no expiry and no way to un-publish an object someone already has the
> URL for.

**Backup bucket (private):**
- Create an S3 bucket (e.g. `terranova-prod-backups-<random>`) in
  your chosen region
- Bucket settings: block all public access ON (backups are private)
- Lifecycle policy (optional): transition to Glacier after 90 days
  to save cost

**Storage bucket (ONLY `orgs/*` public):**
- Create a SECOND S3 bucket (e.g. `terranova-prod-storage-<random>`)
- Block Public Access — **do not uncheck all four.** Leave the two ACL
  options ON and turn OFF only the two policy options, so a *scoped* bucket
  policy can take effect while no ACL can ever make an object public:
  | setting | value |
  |---|---|
  | BlockPublicAcls | **ON** |
  | IgnorePublicAcls | **ON** |
  | BlockPublicPolicy | OFF |
  | RestrictPublicBuckets | OFF |
- Bucket policy → add, noting the `/orgs/*` suffix on the Resource:
  ```json
  {"Version":"2012-10-17","Statement":[{"Sid":"PublicReadOrgLogosOnly",
   "Effect":"Allow","Principal":"*","Action":"s3:GetObject",
   "Resource":"arn:aws:s3:::YOUR-STORAGE-BUCKET/orgs/*"}]}
  ```
  Org logos (`orgs/{org_id}/logo.*`) are the only objects meant to be world
  readable. Everything customer-confidential lives under `sites/` and must not
  be. **Never widen the Resource to `/*`.**

**✅ PREREQUISITE SATISFIED — presigning shipped.** This block used to warn that
nothing in the backend signed anything, so scoping the bucket would break
report/photo/ortho display. That is no longer true. The API now returns
short-lived presigned HTTPS URLs for every confidential object
(`app/core/object_urls.py`; expiry `SIGNED_URL_EXPIRY_SECONDS`, 15 min), and
`orgs/*` logos are deliberately left unsigned because this policy makes them
public. A guard test walks every route's response model and fails on any
`*_url` field that is neither signed nor explicitly allow-listed, so a new
confidential URL cannot quietly ship unsigned.

⇒ On a NEW deployment, apply the scoped policy above from the start.
⇒ On an EXISTING deployment, the scoped policy is now safe to apply — and per
`docs/scoping/presigned-object-urls-2026-08-12.md` the live bucket was already
scoped on 2026-07-11, which is why customer files were failing to load rather
than leaking. Verify with the real-key probe below.

**Verify the scoping actually took effect** (no credentials needed — run it
signed out, from anywhere):
```bash
# Must NOT be 200. 403 = correctly private.
curl -s -o /dev/null -w '%{http_code}\n' \
  "https://s3.<region>.amazonaws.com/<bucket>/sites/<a-real-site-id>/inspections/<id>/reports/<id>.pdf"
```
🔑 Use a **real** key. A nonexistent key returns 403 whether or not the prefix
is public — without `s3:ListBucket`, S3 masks a missing-object 404 as 403 — so
probing a made-up path proves nothing and reads like a pass.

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
  it propose 3 services (backend web, report worker, frontend) +
  1 database

### 2b. Provision

- Confirm the proposed services (you can override plan tiers here)
- Render asks for every `sync: false` env var, one by one. Have your
  Phase 1 outputs ready. `render.yaml` is the source of truth for the
  list; as of 2026-10-16 it prompts for:
  - **Backend** (`terranova-backend`): **`DATABASE_URL`** (see below),
    `SENTRY_DSN`, `CLERK_ISSUER`, `CLERK_JWKS_URL`, `CLERK_AUDIENCE`
    (leave UNSET — lesson 6 below), `CLERK_WEBHOOK_SIGNING_SECRET`
    (paste a temporary NON-blank value; we finalize in Phase 4 — a
    blank one aborts the pre-deploy migration, see 2c),
    `CLERK_SECRET_KEY` (blank = customer invites silently skipped),
    `EDGE_INGEST_SHARED_SECRET` (Phase 5b), `CORS_ORIGINS` (prod value
    `https://app.terranovadronesplatform.com`; on a fresh provision the
    frontend service's canonical URL), `S3_ENDPOINT` / `S3_REGION` /
    `S3_BUCKET` / `S3_ACCESS_KEY` / `S3_SECRET_KEY` (the app-storage
    bucket from 1d), `SMTP_HOST` / `SMTP_USERNAME` / `SMTP_PASSWORD` /
    `SMTP_FROM` (blank for pilot; logs-to-stdout is fine),
    `SLACK_FEEDBACK_WEBHOOK_URL`, `DIGEST_DASHBOARD_URL`,
    `LEAD_NOTIFICATION_EMAIL`.
  - **Report worker** (`terranova-report-worker`): **`DATABASE_URL`**
    (same value as the backend) and `SENTRY_DSN` only. Its five `S3_*`
    vars are `fromService` — inherited from the backend, not prompted
    (an already-provisioned worker needs one blueprint re-sync for the
    inheritance to resolve; see the comment in `render.yaml`).
  - **Frontend** (`terranova-frontend`): `NEXT_PUBLIC_API_BASE_URL`
    (prod value `https://api.terranovadronesplatform.com`; fresh
    provision: the backend service's canonical URL),
    `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY`, `CLERK_SECRET_KEY`,
    `NEXT_PUBLIC_MAPBOX_TOKEN`, `NEXT_PUBLIC_TITILER_BASE_URL`,
    `NEXT_PUBLIC_S3_PUBLIC_URL`, `NEXT_PUBLIC_POSTHOG_KEY` (blank to
    skip analytics), `NEXT_PUBLIC_HELP_CAL_URL` / `NEXT_PUBLIC_DOCS_URL`
    / `NEXT_PUBLIC_STATUS_URL`, `NEXT_PUBLIC_SENTRY_DSN`, and the
    build-time source-map upload trio from Phase 1b: `SENTRY_ORG`,
    `SENTRY_PROJECT` (the slug, lesson 5), `SENTRY_AUTH_TOKEN`.
  - `NEXT_PUBLIC_*` values are inlined at build time: changing one
    later needs a frontend rebuild, not just a restart.
- **`DATABASE_URL` is NOT injected by Render.** Since #256 both the
  backend and the worker declare it `sync: false` (a `\password`
  rotation does not update the connection string Render stores, so
  `fromDatabase` would inject a stale one — the 2026-07-01 outage).
  Paste it yourself, internal form:
  `postgresql://terranova:<PASSWORD>@<internal-host>:5432/<dbname>` —
  the internal host is the bare `dpg-…-a` shown on the Postgres page
  (no `.oregon-postgres.render.com` suffix), the db name is what
  Render generated (`terranova_jroz` today, not `terranova`), and the
  bare `postgresql://` scheme is fine (the backend rewrites it to
  `+asyncpg`, #197). Who else reads this credential and how it is
  rotated: `secrets-rotation.md`.
- Click **Apply** — Render starts building all three services + the DB.
  First build takes ~5–10 min (Docker image build + Node install).

### 2c. Watch the logs

- Backend service → Logs → look for the lifespan startup line:
  `{"event": "startup", "env": "prod", ...}` and then
  `{"event": "taxonomy_validated", "code_count": ...}`
- If startup fails, the most common cause is a missing env var —
  the error message names it; go back to Settings → Environment.
- Migrations run via `preDeployCommand: python scripts/migrate.py`
  (#303/#341). The wrapper logs the target host + db name (password
  redacted), refuses to run against the localhost fallback, and fails
  the deploy loudly on any error — watch the deploy log for its lines.
  A failed migration blocks the deploy (this is the desired behavior).
  Two rules learned the hard way:
  - **The pre-deploy command must be ONE command, never an `a && b`
    chain.** Render does not run it through a shell, so `&&` and
    everything after it are passed as arguments to `a` and silently
    dropped — that is how prod drifted 8 migrations behind, found
    2026-07-10, while every deploy said "Pre-deploy complete!" (#341;
    the comment above `preDeployCommand` in `render.yaml`).
  - The wrapper also aborts the deploy (exit 2) when
    `CLERK_WEBHOOK_SIGNING_SECRET` is blank, so the API can never come
    up with webhook verification off. That is why 2b says to paste a
    temporary non-blank value before Phase 4 supplies the real one.

## Phase 3 — Smoke tests

After all three services show "Live":

### 3a. Backend health

```bash
curl https://api.terranovadronesplatform.com/health
# expect: {"status":"ok"}
# (or the service's canonical onrender URL, today
#  https://terranova-backend-bbqs.onrender.com/health — never the bare
#  terranova-backend.onrender.com, which is someone else's service)
```

### 3b. Frontend loads

- Open `https://app.terranovadronesplatform.com` in a browser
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
- URL: `https://api.terranovadronesplatform.com/api/v1/clerk/webhook`
  (or `https://terranova-backend-<suffix>.onrender.com/…` before the
  custom domain exists)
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
`.github/workflows/weekly-backup.yml`; it runs on the Sunday 06:00 UTC
schedule and on manual `workflow_dispatch` — never on push. The
secrets need to be set before the first Sunday cron fires.

- **First: external access to PG is declared in `render.yaml`, not
  set in the dashboard.** The blueprint carries
  `ipAllowList: [{source: 0.0.0.0/0}]` (#872). Do NOT add the rule
  by hand: an `ipAllowList` declared in the blueprint overwrites the
  dashboard on every sync, and an EMPTY list means *block all
  external connections* — exactly that combination killed the backup
  from 2026-07-05 to 2026-10-16 (the 06-26 deploy-day dashboard rule
  was wiped by the next sync and nobody saw 15 red Sundays). Verify
  after the first sync: Postgres → Info → Networking → "PostgreSQL
  Inbound IP Rules" shows `0.0.0.0/0`. GitHub Actions runners use a
  huge rotating IP range, so this is the only practical value; the DB
  password + TLS remain required.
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
  workflow. Takes ~1.5–2 min (apt install + dump + upload) and ends
  with `[backup] OK — s3://…/pg-dumps/terranova-<YYYYMMDD-HHMMSS>.sql.gz`,
  preceded by a `[backup] recent dumps` listing (on a brand-new
  bucket: "no previous dump to compare against"). A failed run opens
  a `backup-failure` GitHub issue and the next green run closes it
  (#873) — that issue, not the Actions tab, is how you find out.

## Phase 5b — Activate the edge→cloud findings wire (ADR-0033 / C1)

This is what makes a real in-house inspection show up in the web
product. The whole path is merged and deployed already
(`tnv run` → `POST /inspections/resolve` → publish analyzed findings →
publishability hard-gate → `Defect` rows), but it is **inert until the
shared secret is set on both ends**. Until then the publish step logs and
skips — it never blocks the customer's deliverable.

Two ends must carry the *same* value:

| End | Where | Read by |
|-----|-------|---------|
| Cloud | Render → backend → `EDGE_INGEST_SHARED_SECRET` | `settings.edge_ingest_shared_secret`, verified with a constant-time compare in `require_role_or_service` |
| Edge | operator workstation → `~/.tnv/delivery.toml` | `tnv.delivery.credentials.resolve_cloud_publish_secret` |

### 5b-i. Generate the secret

On the operator workstation (Windows PowerShell 5.1):

```powershell
$b = New-Object byte[] 32
(New-Object System.Security.Cryptography.RNGCryptoServiceProvider).GetBytes($b)
-join ($b | ForEach-Object { $_.ToString('x2') })
```

32 bytes / 64 hex chars. Generate it fresh — never reuse a value that
has been pasted into a chat, a ticket, or a screenshot.

### 5b-ii. Set it on the cloud

- Render → `terranova-backend` → Settings → Environment →
  `EDGE_INGEST_SHARED_SECRET` = the value. Render redeploys.
- It is declared `sync: false` in `render.yaml`, so a blueprint re-sync
  will prompt for it rather than clearing it.
- **Blank is a valid, safe state** — it means "service-token path off,"
  and the edge-ingest routes then accept only a human Bearer token.
  There is no boot guard on this one (unlike
  `CLERK_WEBHOOK_SIGNING_SECRET`): a blank value fails *closed* for the
  edge, it does not open a hole.

### 5b-iii. Set it on the edge

Create `~/.tnv/delivery.toml` on the operator workstation
(`C:\Users\<you>\.tnv\delivery.toml`):

```toml
[cloud_publish]
secret = "<the same 64-hex value>"
```

To write it from PowerShell use `WriteAllText` — **not** `Out-File`, `>`, or
Notepad:

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.tnv" | Out-Null
$toml = "[cloud_publish]`nsecret = `"PASTE_64_HEX_HERE`"`n"
[System.IO.File]::WriteAllText("$env:USERPROFILE\.tnv\delivery.toml", $toml)
```

> **Why not `Out-File`:** Windows PowerShell 5.1's `Out-File -Encoding utf8`
> writes a UTF-8 **BOM**. The loader tolerates a BOM as of 2026-07-28, but
> before that fix it failed with `Invalid statement (at line 1, column 1)`
> on a file that looks perfect on screen. Prefer the BOM-free form above.
> To strip a BOM from a file you already wrote (preserves the secret — no
> re-paste needed):
>
> ```powershell
> $p = "$env:USERPROFILE\.tnv\delivery.toml"
> [System.IO.File]::WriteAllText($p, [System.IO.File]::ReadAllText($p))
> ```

- This file is **machine-local and must never be committed** — it sits
  alongside the existing `~/.tnv/last_aircraft.toml` and
  `~/.tnv/dji_sdk.toml`. Do not put the secret in `customer.toml`:
  `customers/` is version-controlled and mirrored to GitHub. (A secret
  there still works, for back-compat, but logs a warning.)
- `$TNV_CLOUD_PUBLISH_SECRET` overrides the file, for CI or a scripted
  multi-site run only — not the daily flow.
- The customer end of the config is just the URL, already committed:
  `customers/permian/customer.toml` → `[delivery.cloud_publish].url =
  "https://api.terranovadronesplatform.com"`.

### 5b-iv. Verify

```bash
# Routes exist (401 = deployed + rejecting unauthenticated; 404 = not deployed)
curl -s --ssl-no-revoke -o /dev/null -w "%{http_code}\n" -X POST \
  -H "Content-Type: application/json" -d '{}' \
  https://api.terranovadronesplatform.com/api/v1/inspections/resolve
```

Then run a real `tnv run --deliver` on a configured site and check
`ShipResult.findings_publish` / `findings_publish_skip_reason`:

| What you see | Meaning |
|---|---|
| `findings_publish.success = True` | Wire is live; `Defect` rows landed and the inspection is marked PROCESSED. |
| `skip_reason = "unpublishable"` | **Expected today.** The detector is sub-`prod`, so the publishability gate correctly refuses to publish. Not a config error — see below. |
| `skip_reason = "no_inspection_id"` | The resolve handshake didn't return an id — check `site.toml`'s `[detect].site_id` + `[detect].mission_id`. |
| `findings_publish.success = False`, status 401 | The two secrets don't match. |
| `findings_publish.success = False`, status 422 | The receiver's publishability hard-gate rejected the envelope. |

> **Honest expectation.** With the detector at `-candidate`, every real
> run today ends at `skip_reason = "unpublishable"` (ADR-0033 D1: publish
> `-prod` findings only). Completing this phase does **not** make
> findings appear in the web product yet — it removes config as the
> blocker so that the moment the detector earns `-prod`, the wire carries
> traffic with no further deploy. Do not "verify" this phase by
> hand-crafting an envelope that claims `-prod`; that writes fiction into
> the prod database.

## Phase 5c — Failure alerting: route it to Slack

**Why this phase exists.** On 2026-07-28 `terranova-report-worker` was found
crash-looping on the Render dashboard. It had been dead for roughly **three
days** — async report-PDF rendering silently not happening. It was noticed
only because someone happened to look at the dashboard.

### The diagnosis — read this before "fixing" anything

The obvious conclusions were all wrong, and each was checked:

| hypothesis | verdict |
|---|---|
| Notifications were switched off | ❌ **Wrong** — `Default Service Notifications` was already set to *Only failure notifications*, destination Email |
| A per-service override suppressed them | ❌ **Wrong** |
| Render doesn't alert on background workers (no health check) | ❌ **Wrong** — it does |
| The email never arrived | ❌ **Wrong** |

Render **did** send it, correctly and specifically:

> **From:** Render `<no-reply@render.com>`
> **Subject:** Server failure detected on terranova-report-worker
> **Body:** `Exited with status 1`

It landed in an inbox holding **27,429 unread messages**.

**The detection layer was never broken. The alert was delivered and buried.**
The defect was *salience*, not monitoring — so the fix is routing, and adding
another detector would have been motion without progress.

### 5c-i. Connect Slack (this is the actual fix)

Render → **Notifications** (left sidebar, under *INTEGRATIONS*) →
**Connect Slack**.

Confirm the settings that are already correct:

- **Notification Destination** — Email, plus Slack once connected
- **Default Service Notifications** — *Only failure notifications*
- Per-service overrides: each service's **Settings → Notifications**

A dedicated Slack channel is out of the inbox and reads in real time. This
workspace already uses a Slack webhook for lead alerts, so the integration is
familiar.

### 5c-ii. Optional: keep a mail paper trail

An Outlook rule on `from: no-reply@render.com` → dedicated folder + flag
keeps the history searchable without relying on anyone spotting it in the
main inbox.

### What we deliberately did NOT build

A scheduled poller against the Render API was scoped, costed (~120 CI
minutes/month at 6-hourly) and **dropped on purpose**. Render's alerting
demonstrably works — it named the service and the exit status. A second
detector reporting into the same unread inbox adds a monitor that is
technically correct and practically invisible: the same defect as a
drift-guard that passes because it stopped checking anything.

Revisit only if a failure occurs that Render's own notifications genuinely
miss — for example a service that is *running but wrong*, which Render does
not report on. That is a different problem from this one.

> **The transferable lesson:** before adding a monitor, confirm the existing
> one actually failed. Here it fired perfectly and nobody saw it. More
> alerting into a channel nobody reads makes the signal-to-noise problem
> worse, not better.

## Phase 6 — Custom domain (optional, can defer)

> **Done for prod:** `api.terranovadronesplatform.com` → backend and
> `app.terranovadronesplatform.com` → frontend are live (both `/health`
> and `/` answer 200 as of 2026-10-16). The steps stay for a re-provision.

- Render → backend service → Settings → Custom Domains → add e.g.
  `api.yourdomain.com`
- Render shows the DNS record you need to add at your registrar
  (a CNAME pointing at the service's canonical onrender name, e.g.
  `terranova-backend-bbqs.onrender.com` — copy it from the page)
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

- **Render's managed PG `ipAllowList: []` means block ALL external
  connections**, and a value declared in the blueprint is re-applied
  on every sync. On 2026-06-26 the rule was added in the dashboard
  (per the then-Phase 5); a blueprint sync on 2026-07-01/02
  overwrote it with the file's `[]`, and the weekly backup failed
  silently for 15 Sundays until #872 moved the value into
  `render.yaml`. **Lesson**: anything the blueprint declares must be
  changed in the blueprint; a dashboard edit of a declared field is
  a time bomb. Documented in Phase 5 above.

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
