# Pilot-readiness evaluation — 2026-06-23

**Status:** open. Memo-only artifact; ranks the remaining gaps between
"works on the founder's laptop" and "first real customer can use it
on real data without losing trust or data." Decision on which gap
to take first happens out-of-band with the platform owner via
AskUserQuestion per [[feedback-ask-before-code]].
**Date:** 2026-06-23.
**Driver:** PR #159 + #161 + #162 closed the multi-tenancy validation
arc (multi-tenant isolation proven by 26 assertions; backend test
suite went from broken to 158/158 CI-gated; branch protection now
blocks red merges to main). With that arc closed, the project-state
memo's "second pilot-readiness step pending" entry has no concrete
target — and the implied "completeness evaluation" it references was
conversational, never written to disk. This memo materialises that
ranking so future-me and future-you can pick from a written artifact
rather than re-deriving it each session.

## Honest scope statement — read first

**Memo-only PR; no code.** Single file under
`docs/scoping/pilot-readiness-eval-2026-06-23.md`. The pattern is the
same as [`three-perspective-evaluation-2026-06-13.md`](three-perspective-evaluation-2026-06-13.md) — surface ranked
options, let the owner pick, scope the chosen move as its own arc
memo if it warrants one.

What this memo IS:
- A ranked inventory of pilot-readiness gaps as of 2026-06-23
- Each gap characterised by **blast radius** (what happens if absent),
  **PR scope** (size / surface), and **dependencies** (what blocks it)
- A recommendation for the immediate next step

What this memo IS NOT:
- A complete platform completeness audit (would need flight ops,
  hardware ops, business ops — those are out of scope for "backend
  + frontend pilot-readiness")
- A commitment to ship any specific gap on any timeline
- A blocker for un-related work (CLI / GUI / operator polish can
  continue in parallel)

## What "pilot-readiness" means here

Bounded definition for this memo:
- "Pilot" = first non-founder customer deploys a real flight, real
  assets, real money-bearing reports on the platform.
- "Readiness" = no class of failure that would cause **reputational
  ruin**, **data loss**, or **compliance violation** in the first 90
  days of that pilot.
- Excludes: feature completeness (we've shipped what we need to
  ship), UX polish (covered by other arcs), strategic positioning
  (ADR-0025 covers that).

Translated: what's the minimum below which we should not invite a
real customer? Everything above that line is "nice to have during
pilot"; everything below it is "must be done before pilot starts."

## Current state (post-#162, 2026-06-23)

What's PRESENT in the backend (`terranova/backend/`):
- ✅ Multi-tenant isolation proven by 26 cross-org assertions (#159);
  drift-guard meta-test prevents new routes from bypassing review
- ✅ Backend test suite 158/158 green in 97s locally
- ✅ Backend CI shard gates every PR (#162); branch protection
  requires it green on main
- ✅ Sentry config wiring (`app/core/sentry.py`); no-op when
  `SENTRY_DSN` unset
- ✅ Structured logging via structlog (`app/core/logging.py`)
- ✅ Request-ID middleware (`app/middleware/request_id.py`)
- ✅ Auth middleware (`app/middleware/auth.py`); Clerk-backed
- ✅ Error handlers (`app/middleware/errors.py`)
- ✅ CORS config
- ✅ Lifespan validation: taxonomy codes vs correlation rules
- ✅ Basic `/health` endpoint (returns `{"status": "ok"}`)
- ✅ Clerk webhooks for org/user provisioning
- ✅ Defect-photo S3 upload + signed URL retrieval
- ✅ Report generation pipeline (Jinja → WeasyPrint → S3)

What's MISSING or WEAK (the eval's actual subject):
- ❌ Backup + restore procedure (zero scripts, zero docs)
- ❌ Audit logging — who did what, when (zero matches in code)
- ❌ Rate limiting / abuse protection (zero matches in code)
- ❌ Health endpoint doesn't check DB connectivity or external
  dependencies; no readiness vs liveness split
- ❌ Sentry DSN provenance — config exists; is it actually set in
  any deployment env? Are alerts firing somewhere?
- ❌ Secrets rotation runbook (no procedure for Clerk keys,
  S3 keys, Sentry DSN, DB password)
- ❌ Load test (no locust / k6 / synthetic traffic)
- ❌ Incident response runbook
- ❌ Hosting target unspecified — backend is `pip install`-able and
  there's a `terranova/infrastructure/docker-compose.yml` for local
  dev, but no Dockerfile-for-prod / Render config / Fly config /
  k8s manifests / Terraform that I can find

## Methodology

1. Grep-level scan of `terranova/backend/app/` for keywords matching
   each candidate gap (rate.limit, audit, sentry, backup, etc.)
2. Cross-reference with the project-state memo's already-noted gaps
3. Cross-reference with `terranova/CLAUDE.md` for "sacred" invariants
   (multi-tenancy is the only one explicitly called sacred)
4. Mental-model walk of "what would I tell a first pilot customer
   about how this platform handles their data" — surface anything I
   couldn't honestly answer

What this method DOES NOT do:
- Penetration test
- Threat model
- Performance benchmark
- Compliance audit against a specific framework (SOC2 / ISO 27001 /
  NERC CIP — those are separate exercises)

So treat the rankings below as **the founder's honest internal
view, not an external auditor's report.**

## Findings

### Tier S — must be done before pilot starts

**S1. Backup + restore procedure.** Blast radius: total customer
data loss if Postgres dies. Restore-trust cost: probably terminal
for the pilot relationship. PR scope: ~1 PR — nightly `pg_dump`
script (could run in GitHub Actions, S3 destination), restore-test
runbook in `docs/operator/runbooks/`, drill performed against a
fresh DB to prove the restore actually works. Dependencies: hosting
target picked (the script needs to know WHERE Postgres lives in
prod). Estimated effort: 4-6 hours including the proof-restore.

**S2. Audit logging.** Blast radius: compliance failure for
NERC-CIP-relevant utility customers (per ADR-0025 the in-focus
verticals are solar + substation, and substation customers are
typically NERC-CIP-relevant); generic "who deleted my defect"
investigability for everyone else. PR scope: ~1-2 PRs — new
`audit_log` table (Alembic migration), middleware that records
`(timestamp, user_id, org_id, route, method, resource_id, action)`
for every authenticated mutation, query API or operator-side view.
Dependencies: none. Estimated effort: 6-10 hours.

**S3. Rate limiting.** Blast radius: a single bad actor can DoS
the API, exhaust S3 budget on the defect-photo upload endpoint,
or rack up Sentry events. Less reputational than S1/S2 but still
"how did this happen" rather than "we expected this." PR scope:
~1 PR — install `slowapi` (FastAPI-native), register middleware,
set per-IP limits per route group (auth endpoints stricter than
GET endpoints; POST/file-upload strictest). Dependencies: none.
Estimated effort: 3-4 hours.

### Tier A — very high but not strictly blocking

**A4. Production-grade `/health` endpoint.** Current endpoint is
`{"status": "ok"}` — fine for "service is up" but doesn't tell a
load balancer whether the DB is reachable or whether Sentry
initialization actually worked. Split into `/health/live` (process
is alive — no DB ping, cheap, used by k8s liveness) and
`/health/ready` (process can serve traffic — DB ping, S3 reachable,
used by k8s readiness / load balancer). PR scope: ~1 PR, ~50 LOC.
Estimated effort: 2 hours.

**A5. Confirm Sentry is actually wired up in deployments.** The
config exists; it's a no-op when `SENTRY_DSN` is unset. Need to
verify (a) the DSN is set in whatever deployment target gets
picked, (b) test events arrive at the dashboard, (c) an alert
fires on a sample error. Not really a PR — it's an ops checklist.
Estimated effort: 1-2 hours of ops work once the deployment target
exists.

### Tier B — good to have during pilot, not blocking

**B6. Secrets rotation runbook.** Write the procedure for rotating
Clerk webhook secret, Clerk JWKS, S3 access keys, DB password,
Sentry DSN. Doesn't need code; needs `docs/operator/runbooks/`.
Estimated effort: 2-3 hours of writing + a dry-run of each rotation
against staging if it exists.

**B7. Incident response runbook.** When the first 500 fires in
prod and the customer pages, what does the founder do? Write the
sequence: where the logs are, where Sentry is, where the DB
console is, how to roll back, how to communicate to the customer.
Estimated effort: 2-3 hours.

**B8. Load test.** Spin up a synthetic-traffic harness (locust or
k6) to characterise latency at expected pilot volumes (dozens of
sites × hundreds of defects × low concurrent users). Pre-pilot
smoke test rather than production gate. Estimated effort: 4-6
hours.

### Tier C — out of scope for "pilot-readiness" but flagged

**C9. Hosting target.** The eval surfaced that there's no
Dockerfile-for-prod / Render config / Fly config / k8s manifests
in the repo. The backend Docker setup in `terranova/infrastructure/
docker-compose.yml` is for **local dev only** (it mounts source
code, runs uvicorn with --reload). Whoever deploys this for the
first pilot will need to pick a hosting target. NOT a backend
code task; deferred to a separate decision.

**C10. SOC2 / compliance posture.** Out of scope for this eval;
audit logging (S2) is the closest in-scope task that supports
future compliance work. Full SOC2 readiness is a months-long
effort that's premature pre-pilot.

## Recommendation

**Take S2 (audit logging) first.** Rationale:
1. Of the three Tier-S items, it's the only one with **customer-
   facing differentiation** — utility customers (per ADR-0025's
   in-focus substations) expect NERC-CIP-style traceability, and
   having an audit-trail story turns "Terranova" from "drone
   inspection SaaS like the others" into "drone inspection SaaS
   you can actually use in regulated environments."
2. It's **code-only** — no dependency on a hosting target being
   picked first (vs S1 backup which needs to know WHERE Postgres
   lives in prod).
3. It's a **discrete, testable unit** — a new table, new
   middleware, new tests. Fits the [[feedback-small-bite-prs]]
   sweet spot at ~1-2 PRs.
4. It **prevents the next class of pilot-readiness gap from
   becoming latent**: once audit logging is in place, every future
   sensitive endpoint automatically gets recorded, so we don't
   accumulate audit-gap debt the way the test suite accumulated
   un-run-debt.

**S1 (backup) is a close second** but is gated on the hosting-
target decision (C9). Doing S1 before C9 means writing scripts
against a target we haven't picked yet, which would mostly get
thrown away.

**S3 (rate limiting) is the cheapest** but doesn't differentiate;
defer to either a quick post-pilot follow-on or pre-pilot if the
calendar allows.

## Open questions (to surface before scoping the chosen arc)

1. **Hosting target**: where will the first pilot actually run?
   Render? Fly? Railway? Self-hosted? Bare-metal? This determines
   the shape of S1 (backup script destination), A4 (which probes
   the platform expects), and A5 (where the SENTRY_DSN env var
   gets set).
2. **Audit log retention policy**: 90 days? 1 year? 7 years (NERC
   CIP §1300)? Affects table size + archival strategy.
3. **Audit log query surface**: operator-side CLI (mirrors the
   existing `audit-dashboard`)? Customer-side UI (`/audit` page
   in the Next.js frontend)? Both? Affects PR count.
4. **Rate-limit storage backend**: in-process (slowapi default,
   fine for single-instance) or Redis (required for multi-instance
   prod)? Couples to the hosting-target question.
5. **Is there a target pilot customer + date yet?** If so, gate
   the order on which gaps must be done before that date. If not,
   prioritise by blast radius (this memo's ordering stands).

## What this memo doesn't claim

- That the 8 gaps above are the only pilot-readiness items. New
  ones can surface during scoping of the chosen arc.
- That the rankings are objective. They're the founder-author's
  best judgement weighted by the in-focus verticals (solar +
  substation per ADR-0025).
- That any specific gap is "easy." Each one I'd take seriously.

## Cross-references

- `terranova/CLAUDE.md` — declares multi-tenancy as the only
  "sacred" invariant; multi-tenancy is now PROVEN (#159 + #161).
- `docs/scoping/three-perspective-evaluation-2026-06-13.md` — prior
  meta-eval; closed via Move A landing at #136. This memo is the
  same pattern applied to a different lens.
- Project-state memo (in auto-memory) — has the current shipped
  list. Update it after picking the next move.
- ADR-0025 — solar + substation in-focus; methane + agriculture
  stewardship. Substation in-scope is what makes S2 (audit logging)
  the highest-leverage Tier-S pick.
