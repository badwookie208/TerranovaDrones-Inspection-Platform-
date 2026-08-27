# C9 hosting-target decision — 2026-06-23

**Status:** closed. Decision recorded; no code in this PR. The
follow-on PRs (S1 backup, A4 better-health, A5 verify-Sentry-on,
rate-limit-X-Forwarded-For) scope themselves against this target.
**Date:** 2026-06-23.
**Driver:** Pilot-readiness eval ([`pilot-readiness-eval-2026-06-23.md`](pilot-readiness-eval-2026-06-23.md))
flagged C9 as the decision that unblocks S1 and shapes A4/A5 + the
rate-limit X-Forwarded-For follow-on from #169.

## Decision

**Pilot deploys on Render.** Managed Postgres+PostGIS service +
Docker-based web service for the FastAPI backend + Next.js static
build (or Render's Static Site service) for the customer frontend.

## Rationale

Render scored highest on the founder-pre-pilot weighting:

| Criterion | Weight | Render | Fly.io | Hetzner+Coolify | Railway |
| --------- | ------ | ------ | ------ | --------------- | ------- |
| Founder DX (git push deploy) | high | ✅ best | ⚠️ Fly machines + volumes are extra concepts | ⚠️ Coolify ok but more setup | ✅ very polished |
| Managed PG+PostGIS works out of box | high | ✅ extension built in | ⚠️ apt-install per VM | ⚠️ manual | ✅ template |
| Ops burden (security patches, upgrades, SSL) | high | ✅ vendor handles | ⚠️ some Fly machine ops | ❌ founder oncall for everything | ✅ vendor handles |
| Cost at pilot scale (~1 customer) | medium | $14–25/mo | $10–20/mo | $5–10/mo (+ founder hours) | $10–15/mo (usage-based, can spike) |
| Maturity / longevity | medium | ✅ established | ✅ established | ✅ Hetzner is ancient | ⚠️ pricing volatility |
| Data residency (EU option for utility customer) | low pre-pilot | ❌ US-only | ✅ multi-region | ✅ Hetzner EU sites | ⚠️ US-first |
| Multi-region cold start | low pre-pilot | ❌ single region | ✅ first-class | ⚠️ DIY | ❌ |

**The two factors that decided it**: (1) **PostGIS extension works on
Render's managed Postgres without a manual install step** — Fly
requires apt-installing PostGIS into a Postgres VM, which adds
upgrade-path complexity. (2) **The solo-founder weight on ops burden**
— every hour spent patching kernels is an hour not spent on product.
Render eats that work.

## Caveats explicitly accepted

- **US-only data centers.** If a near-term pilot customer demands EU
  data residency (likely for utility/NERC-CIP customers in Europe),
  the migration path is Render → Fly.io (the other top scorer).
  Re-cost at that point. **For the first pilot, assume US customer.**
- **Cost spikes if traffic spikes.** Render's web-service tier scales
  per instance — burst traffic above the configured instance count
  results in 503s, not auto-scaling cost. Acceptable for pilot.
- **No multi-region failover.** Single region = single point of
  outage. For pilot scale this is the right trade-off; revisit when
  the second pilot customer lands.
- **Render web-service instances cold-start.** First request after
  idle is slow (~5–15s). Mitigation: enable the always-on tier ($7
  → $25/mo upgrade) before pilot launch, OR accept the cold start
  for low-traffic pilot.

## What this unblocks

**S1 backup + restore** (next Tier-S after this decision):
- Render's managed PG includes daily backups with 7-day retention
  built in (free for paid PG instances) — this covers the
  **operational** backup need.
- For **disaster recovery** beyond the 7-day window: a separate
  weekly `pg_dump` job that writes to S3 (Render → external S3
  bucket; or use Render's PG point-in-time recovery on the Pro tier).
- Restore-test runbook lives in `docs/operator/runbooks/` (to be
  written).
- **Decision deferred to S1 PR**: weekly external dump (paranoid,
  cheap) vs Pro-tier PITR (~$50/mo upgrade; not pilot-essential).

**A4 better /health endpoint**:
- Render uses `/health` GET for health checks; no separate readiness
  vs liveness distinction (single signal: 2xx = healthy, 5xx =
  recycle instance).
- A4's task simplifies to: make `/health` ping the DB + return 5xx
  if PG is unreachable; keep the response cheap (<100ms typical).

**A5 verify Sentry actually on in deploy**:
- `SENTRY_DSN` env var set via Render dashboard → Settings → Environment.
- A5's task simplifies to: set the DSN on the deployed service,
  trigger a sample error via a debug route or test endpoint, confirm
  it lands on the Sentry dashboard.

**Rate-limit X-Forwarded-For follow-on** (filed inline in `#169`):
- Render sets `X-Forwarded-For` with the real client IP first,
  Render's proxy IP last (standard reverse-proxy behavior).
- The slowapi `key_func` swap is a 5-line change: use
  `request.headers.get("X-Forwarded-For", "").split(",")[0].strip()`
  or any of the standard rate-limit-by-real-IP helpers. Defer to a
  small follow-on PR after the initial Render deploy lands.

## Out of scope for THIS memo

- Actually deploying. This memo picks the target; the first deploy
  is a separate task (creating the Render account if not done,
  setting up services, configuring env vars from `.env.example`,
  pointing DNS, etc.). That deserves its own runbook in
  `docs/operator/runbooks/render-deploy.md` once attempted.
- Staging environment decision. Render's blueprint supports
  multi-env; deciding whether pilot needs staging-before-prod is
  a separate call.
- Domain / SSL cert. Render handles SSL for `*.onrender.com`
  subdomains automatically; custom domain decision is separate.
- Frontend hosting choice (Render Static Site vs Vercel vs
  Cloudflare Pages). The backend decision is the load-bearing one;
  frontend can move independently.

## Cross-references

- [`pilot-readiness-eval-2026-06-23.md`](pilot-readiness-eval-2026-06-23.md) C9 + S1 + A4 + A5 entries
- `terranova/infrastructure/docker-compose.yml` — local-dev only;
  prod will use Render's PG service, not this container
- `terranova/backend/.env.example` — the env vars Render needs in
  Settings → Environment
- `terranova/backend/app/middleware/rate_limit.py` X-Forwarded-For
  note (filed by #169)
