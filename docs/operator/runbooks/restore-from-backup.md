# Runbook — restore Postgres from backup

**Audience:** founder, at 2am, panicked. Read top-to-bottom.
**Drill cadence:** quarterly minimum; immediately after any change to
`backup_to_s3.sh`, `restore_from_s3.sh`, or the prod schema.

There are **two backup layers**, in order of recovery preference:

1. **Render's built-in daily PG backup** (7-day rolling window).
   Recover from the Render dashboard. Use this for *yesterday it
   broke* situations — fastest path back.
2. **Weekly external pg_dump in S3** (extends retention beyond 7
   days). Use this when Render's window doesn't cover the corruption
   point — *we discovered the bug 3 weeks ago* situations. This
   runbook covers this path.

Decision flow:

```
Is the corruption / data-loss within the last 7 days?
├── YES → Use Render dashboard backup (skip this runbook)
└── NO  → Use the weekly S3 dump (continue below)
```

## Layer 1 — Render dashboard restore (when within 7-day window)

1. Render dashboard → your Postgres service → **Backups** tab
2. Pick the timestamp closest to (but before) the corruption point
3. Click **Restore from backup** → choose a **new** target DB name
   (do NOT overwrite the live prod DB directly; restore into a
   sibling instance so you can compare)
4. Point a staging web-service at the restored DB and run smoke
   queries (see "Sanity checks" below)
5. If healthy, promote the restored DB by repointing prod's
   `DATABASE_URL` to it. Old prod DB becomes the failover.

Skip the rest of this runbook for the 7-day-window path.

## Layer 2 — Restore from the weekly S3 dump

### Prerequisites

- `aws` CLI configured with credentials that can read the backup
  bucket (`s3:GetObject` + `s3:ListBucket` on `s3://${BACKUP_S3_BUCKET}`)
- `psql` + `pg_dump` installed locally (Postgres 15 client matching
  prod major version)
- A **fresh** Postgres database to restore INTO. Options:
  - Render: spin up a new PG instance (Settings → New → PostgreSQL)
  - Local: `createdb terranova_restore` against your local PG
  - Docker: `docker run -d --name pg-restore -e POSTGRES_PASSWORD=x -p 5432:5432 postgis/postgis:15-3.4`
- `RESTORE_DATABASE_URL` = connection string for the fresh target
- `RESTORE_S3_URI` = `s3://<bucket>/pg-dumps/terranova-YYYYMMDD-HHMMSS.sql.gz`

### Step 1 — Find the right backup

```bash
aws s3 ls s3://${BACKUP_S3_BUCKET}/pg-dumps/ --human-readable
```

Pick the timestamp **just before** the corruption point. Copy the
filename.

### Step 2 — Run the restore script

```bash
export RESTORE_S3_URI="s3://your-bucket/pg-dumps/terranova-20260623-060000.sql.gz"
export RESTORE_DATABASE_URL="postgres://terranova:PASSWORD@new-pg-host:5432/terranova_restore"
export AWS_DEFAULT_REGION="us-east-1"  # or wherever your bucket lives

bash terranova/backend/scripts/restore_from_s3.sh
```

The script will:
- Download the gzipped dump from S3
- Refuse to run if the target DB has any non-empty user tables
  (override with `RESTORE_ALLOW_NONEMPTY=1` only for the drill
  against a known-empty test DB)
- `CREATE EXTENSION postgis` if missing
- Replay the dump via `psql --set ON_ERROR_STOP=1`
- Print row counts on the 6 core tables as a sanity check

### Step 3 — Sanity checks

After the script exits 0, run these queries against the restored DB
to confirm the data looks right:

```bash
psql "$RESTORE_DATABASE_URL" -c "
SELECT
  (SELECT count(*) FROM organizations) AS orgs,
  (SELECT count(*) FROM users) AS users,
  (SELECT count(*) FROM sites) AS sites,
  (SELECT count(*) FROM inspections) AS inspections,
  (SELECT count(*) FROM defects) AS defects,
  (SELECT count(*) FROM audit_log) AS audit_rows,
  (SELECT max(timestamp) FROM audit_log) AS most_recent_event;
"
```

The `most_recent_event` timestamp should be approximately the moment
the backup was taken (Sunday 06:00 UTC of the chosen week).

### Step 4 — Promote the restored DB

Once you're satisfied the restored data is correct:

1. Render dashboard → web service → Settings → Environment →
   change `DATABASE_URL` to point at the restored PG
2. Trigger a re-deploy (or wait for the rolling deploy)
3. Hit `/health` to confirm the service is up
4. Monitor Sentry for any startup errors

The old (corrupt) prod DB stays as a forensic copy — don't delete it
for at least 30 days while you confirm the restored version is
behaving correctly.

## How you find out the weekly backup broke

The `weekly-backup` workflow failed every Sunday from 2026-07-05 to
2026-10-11 and nobody noticed — a red run in the Actions tab notifies no
one. Since #873 a failure is surfaced two ways:

- **A GitHub issue labelled `backup-failure`** is opened on the first
  failed run (you get the e-mail; it sits on the repo front page), commented
  on by each further failure, and **closed automatically by the next green
  run**. The issue body lists what to check, in order (allowlist → secret →
  dump size → AWS keys).
- **Every run's log prints the last 8 dump sizes** from the bucket, and the
  run **fails with exit 3 if today's dump is under 50 % of the largest of
  those 8** — after uploading it, so nothing is lost. The baseline is the
  window maximum, not last week's dump, so a shrink stays red every week
  until the large dumps age out; it cannot quietly become its own baseline.
  A sharp shrink usually means the secret points at the wrong database. If
  it is deliberate (a data purge), run with the `allow_shrink` input — you
  will need it weekly for up to 8 weeks. A run whose bucket listing fails
  after the upload exits 4 (the dump is safe, the guard could not run), and
  a scheduled run that hits the 30-minute timeout also opens the issue.

Drill the reporting path without touching the database: Actions →
weekly-backup → Run workflow → `self_test = fail`. Then run it again
normally and watch the issue close.

## Drill checklist (run quarterly)

Quarterly, walk through this runbook AGAINST a real backup
(production OR a synthetic one created on the spot) to prove the
procedure still works.

- [ ] Spin up a fresh test DB (Docker or Render side-instance)
- [ ] Run `restore_from_s3.sh` against it with `RESTORE_ALLOW_NONEMPTY=0`
- [ ] Confirm the sanity-check query returns expected row counts
- [ ] Confirm `audit_log.most_recent_event` is plausible
- [ ] Tear down the test DB
- [ ] If anything broke: open an issue, fix it, re-run the drill

## Local proof-of-procedure (the drill that's been done once)

For initial validation, the procedure was exercised against the
local `terranova_test` DB without S3 (`pg_dump | psql` round trip)
on 2026-06-23 as part of the S1 PR:

- Seed: 1 organization, 1 user, 1 site in source DB
- `pg_dump --format=plain --no-owner --no-acl --quote-all-identifiers
  | gzip -9` → 3922-byte dump
- `CREATE EXTENSION postgis` on fresh target
- `gunzip -c | psql --set ON_ERROR_STOP=1`
- Verify: row counts on `organizations`, `users`, `sites` all match
  the source (1 / 1 / 1) ✅

The S3 leg is mechanical (`aws s3 cp` is well-tested upstream); the
risky part is the dump+restore cycle round-tripping correctly with
the PostGIS extension state. That round-trip is now proven for this
schema version. Re-run the drill after any model migration that
touches geometry columns or adds new enums.

## What this runbook does NOT cover

- **Point-in-time recovery** below the backup cadence (granularity
  is 7 days via Render daily backups + 1 week via S3). Filed in C9
  memo as the Pro-tier PITR (~$50/mo) upgrade option.
- **Application-layer recovery** if reports / defects / inspections
  have moved through an external workflow (Clerk webhook events,
  S3-stored report PDFs). Those artifacts live outside Postgres and
  are not recovered by this procedure. PDF reports are regenerable
  from inspection data; webhook re-deliverables ask Clerk.
- **Restore from Render's own backups directly via the dashboard**
  (covered as Layer 1 above; no script needed).

## Cross-references

- `docs/scoping/c9-hosting-target-2026-06-23.md` — the decision to
  use Render's managed PG, with the daily-backup vs PITR trade-off
- `terranova/backend/scripts/backup_to_s3.sh` — the dump script run
  weekly by `.github/workflows/weekly-backup.yml`
- `terranova/backend/scripts/restore_from_s3.sh` — the script this
  runbook drives
- `docs/scoping/pilot-readiness-eval-2026-06-23.md` S1 entry — the
  blast-radius rationale for why this work matters
