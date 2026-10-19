# ISO control-map re-map — gaps surfaced (internal annex, 2026-10-16)

**Internal. Not for customer distribution.** This annex carries the dates
and operational specifics that the customer-facing control map
(`compliance/frameworks/iso_27001_control_map.md`) states only by control.
Source: the 2026-10-16 re-map of the map against the hosted platform
(PRs #877, #878); every item was verified against the repository or a
live check on that date.

## Repository and change control
- GitHub Dependabot alerts: **enabled 2026-10-19** (`PUT …/vulnerability-alerts`
  → 204). Secret scanning: **not available** on this private personal
  repository without GitHub Advanced Security (`PATCH` → 422, 2026-10-19);
  compensating control is the pre-commit grep for live key prefixes.
- Dependabot (`.github/dependabot.yml`) watches `pip` at the repo root —
  the desktop tool's `requirements.txt` — and `github-actions` only. **Not
  covered: `terranova/backend/pyproject.toml` (production backend) and the
  frontend / mobile npm packages.** No scan runs in CI; `pip-audit` is a
  manual script (`bin/tnv-sca-scan.ps1`).
- Branch protection on `main` — **hardened 2026-10-19**: `enforce_admins`
  on; force-pushes and deletion blocked; seven required checks (the five
  pytest / Playwright shards plus migration-drift and the mobile tests).
  **Still no required pull-request reviews**, deliberately: a solo owner
  cannot approve their own PR and would be locked out; enable the day a
  second maintainer exists. `docs/operator/runbooks/secrets-rotation.md`
  ("required reviews per #163") remains wrong on that one point.
- No staging environment; the developer laptop is also the desktop
  production machine (`sites/`, `customers/`). Application rollback IS
  documented (Render "Rollback to this deploy", incident-response.md
  playbook A) but has never been drilled.

## Continuity
- The weekly off-site backup **failed every Sunday from 2026-07-05 to
  2026-10-11** (DB allowlist `[]` applied by a blueprint sync; fixed by
  #872, made visible by #873). First green scheduled run expected
  2026-10-18.
- **No restore from a production backup has ever been drilled**; the only
  drill (2026-06-23) was local, pre-go-live, on a three-row seed.
- **No hosted RTO / RPO**; the BCP is laptop-only. Single Render region;
  no PITR; incident-response drill log empty; Sentry→Slack alerting not in
  the repo (Render→Slack is a dashboard step).

## Suppliers and data
- **No contract copy, DPA or attestation on file** for Render, AWS S3,
  Clerk, Sentry, GitHub or Mapbox. The DPA template §6 defaults to ≥30
  days' notice before enabling a sub-processor; these have been in use
  since 2026-06-26 — check whether any signed DPA carries the clause.
- S3 region recorded inconsistently (`us-west-2` in incident-response.md
  vs `us-east-1` in the restore runbook); truth is in `S3_REGION` /
  `AWS_DEFAULT_REGION`. No encryption-at-rest setting recorded for S3 or
  Postgres. No S3 access logging recorded. No lifecycle rule on the
  storage bucket.
- The API edge's TLS floor was measured externally on 2026-10-16 (Qualys SSL Labs, both Render ingress IPs): TLS 1.2 and TLS 1.3 only — no TLS 1.0 / 1.1 / SSL 3 — on both ingress IPs (216.24.57.16, 216.24.57.18), grade A; so the floor is TLS 1.2. A local `openssl` probe the same day was discarded — it terminated at the operator machine's antivirus TLS-interception proxy, not at Render's edge. The DPA template §5 says "TLS 1.3 minimum".
  ⚠ Lesson: `openssl s_client` from the operator machine is **not** a
  measurement of anything remote — Norton intercepts all TLS on that box
  (memory: reference-norton-tls-interception).
- The audit-log "daily WORM snapshot to S3 Object Lock" is planned, not
  provisioned; 10-year retention has no purge or enforcement.

## Application
- Deleting a site, defect or organisation **orphans its S3 objects**
  (the only `store.delete` call is a report-upload rollback).
- Role changes and deactivations are audited as `PATCH /api/v1/users/{id}`
  + status only — **no before/after values**; Clerk-side role changes
  arrive via the webhook, which `AuditMiddleware` excludes. Audit insert
  failures degrade silently; GET requests are never audited.
- No Postgres row-level security; tenancy is application-layer only.
- Edge-ingest shared secret and delivery credentials are **plaintext in
  `~/.tnv/delivery.toml`** on the operator machine; the field app's SQLite
  copy of site data is unencrypted; field photos are stored with EXIF/GPS
  as uploaded.
- **Measured 2026-10-19 from the Clerk dashboard (production application):**
  exactly **one user account exists — the owner's** (created 2026-06-28,
  last sign-in 2026-09-08); no customer, pilot or staff account has ever
  been created, and no unexpected account exists. **No MFA strategy is
  enabled** (SMS unavailable, authenticator app off, backup codes off) and
  "Require multi-factor authentication" is off — the single account that
  administers every tenant is password-only. Recommended, in order:
  enable authenticator app + backup codes, enrol the owner, then require
  MFA. Organizations are NOT ENABLED and sign-up is Invite-only. So no account can create an organisation, the
  slug-based `organizationMembership.created` / `organization.deleted`
  handlers are dead code in production, and the tenant-takeover path has
  no entry point today. ⛔ Do not enable Organizations in Clerk before the
  backend matches on `clerk_org_id` instead of slug and drops organisation
  create/delete from the webhook.
- PostHog `identify(email, …)`: the e-mail is the distinct id — PII to
  PostHog whenever the key is set.
- The Mapbox token's URL restriction is a Mapbox dashboard setting, not
  recorded in the repo.

## Sibling documents still describing the laptop (re-issue each)
`compliance/frameworks/access_control_policy.md` · `privacy_pii_protection.md`
§1 · `cloud_service_governance.md` §1.1 · `compliance/runbooks/
business_continuity_plan.md` · `threat_intelligence_consumption.md` ·
`compliance/agreements/data_processing_addendum_template.md` §5.
