# Audit logging arc — 2026-06-23

**Status:** open. Arc memo for the audit-logging pilot-readiness gap
picked from [`pilot-readiness-eval-2026-06-23.md`](pilot-readiness-eval-2026-06-23.md) (Tier-S2). Memo-only
PR; the code PR(s) come after the platform owner accepts or amends
the decisions below.
**Date:** 2026-06-23.
**Driver:** Pilot-readiness eval surfaced audit logging as the
highest-leverage Tier-S gap (customer-facing differentiation for
in-focus substation vertical per ADR-0025; NERC CIP-relevant; code-
only with no hosting-target dependency).

## Honest scope statement — read first

**This memo proposes a 2-PR arc (α: table + middleware; β: query
surface).** Each PR is sized to fit the [[feedback-small-bite-prs]]
sweet spot (~300-450 LOC). The memo commits to defaults on the
decisions where the founder's stated direction (ADR-0025 substation
focus + solo-engineer minimum-viable) makes the answer clear, and
explicitly flags the decisions where it doesn't.

**Out of scope for this arc:**
- Customer-side `/audit` UI in the Next.js frontend (deferred to
  PR γ if/when a customer asks for it; otherwise the operator CLI
  surface in PR β is sufficient)
- Compliance-framework-specific reports (NERC CIP CIP-007 reports
  etc.) — separate exercise; PR β's query surface is the substrate
  those reports would build on
- Tamper-evident logging (hash chains, signed entries) — overkill
  for pilot; future exercise if a customer's audit team requires
- Real-time alerting on audit events (suspicious activity
  detection) — separate exercise

## What this arc DOES commit to

PR α (`feat(backend): audit_log table + middleware`):
- New `audit_log` table via Alembic migration
- Middleware that records every authenticated mutation
- Tests: middleware coverage, multi-tenant isolation (audit entries
  scope by `organization_id`), drift-guard for "every mutating
  route has an audit-entry on success"
- ~300-400 LOC estimate

PR β (`feat(backend): audit_log query API + operator CLI`):
- New `GET /api/v1/audit-log` endpoint with filters
- Operator-side `tnv audit-log` subcommand (mirrors the existing
  `tnv audit-dashboard` pattern but queries the SaaS, not operator
  artifacts)
- ~250-350 LOC estimate

Both PRs go through the backend CI shard (#162) automatically.

## Schema decision (PR α)

```sql
CREATE TABLE audit_log (
    id              BIGSERIAL PRIMARY KEY,
    timestamp       TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    organization_id UUID NOT NULL REFERENCES organizations(id),
    user_id         UUID REFERENCES users(id),  -- nullable for webhook events
    actor_type      VARCHAR(32) NOT NULL,        -- 'user' | 'clerk_webhook' | 'system'
    actor_label     VARCHAR(256),                -- denormalised for survivability if user is deleted
    method          VARCHAR(8) NOT NULL,         -- HTTP verb
    path            VARCHAR(512) NOT NULL,       -- e.g. /api/v1/defects/{defect_id}
    resource_type   VARCHAR(64),                 -- 'defect' | 'inspection' | 'site' | ...
    resource_id     UUID,                        -- the parametrised ID from the path
    action          VARCHAR(32) NOT NULL,        -- 'create' | 'update' | 'delete' | 'acknowledge' | 'resolve' | ...
    status_code     INTEGER NOT NULL,
    request_id      VARCHAR(64),                 -- from RequestIdMiddleware, joins to structlog
    metadata        JSONB DEFAULT '{}'::jsonb    -- arbitrary extra context per route
);

CREATE INDEX idx_audit_log_org_timestamp ON audit_log (organization_id, timestamp DESC);
CREATE INDEX idx_audit_log_resource ON audit_log (resource_type, resource_id);
CREATE INDEX idx_audit_log_user ON audit_log (user_id) WHERE user_id IS NOT NULL;
```

Decisions baked in:
- **BIGSERIAL not UUID** for the primary key — sequential IDs make
  pagination + ORDER BY trivial; high-volume audit logs benefit from
  smaller index entries
- **Denormalised `actor_label`** — if a user is later deleted, the
  log entry must survive with a human-readable identifier
- **`request_id` column** — joins audit entries to the existing
  structlog stream via the existing `RequestIdMiddleware`; one row
  per request, structlog has the verbose call detail
- **`metadata JSONB`** — escape hatch for per-route context
  (e.g., for a defect acknowledgement, store the `notes` field
  contents)
- **Org-scoped indexes** — every query is org-scoped per
  multi-tenancy; primary index supports the common "last N
  events for this org" query pattern

## Middleware decision (PR α)

Hook point: **`app/middleware/audit.py`**, registered after auth
middleware in `app/main.py` so user context is available.

```python
class AuditMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        if self._should_audit(request, response):
            await self._record(request, response)
        return response
```

`_should_audit` policy:
- **Method in {POST, PATCH, DELETE}** → always audit
- **Method = GET** → NEVER audit (read-volume would dominate the
  log; pilot scale doesn't need read-trace; can be added per-route
  later if a regulated customer requires read audit)
- **Status code 2xx or 4xx** → audit (4xx records "user tried to
  do X and was denied" which is valuable for security review)
- **Status code 5xx** → don't audit (request failed mid-flight;
  Sentry has the full trace; no business event to record)
- **Specific routes excluded**: `/health`, `/clerk/webhook` (the
  webhook has its own provenance via Clerk's signing; out-of-band)

`_record` extracts:
- `user_id`, `organization_id` from `request.state.user` (auth
  middleware populates this)
- `action` derived from method + path heuristic (POST → create;
  PATCH → update; DELETE → delete; explicit override via a
  per-route decorator for verbs like "acknowledge" / "resolve")
- `resource_type` + `resource_id` parsed from the path pattern
- `metadata` populated by an optional per-route callback (set via
  decorator `@audit_metadata(lambda req: {"notes": req.json["notes"]})`)

## Retention + storage decisions (DEFAULTS, flag for owner)

**Storage**: append to main Postgres in the `audit_log` table.
Rationale: simplest, no new infra, fine for pilot scale (one
customer × hundreds of defects × low mutation rate = <100K rows
in year one). Defer separate DB / S3 archival until volumes warrant.

**Retention**: 90 days by default, configurable via a
`AUDIT_LOG_RETENTION_DAYS` env var. Rationale: covers operational
investigation window without committing to a regulatory schedule
(NERC CIP CIP-007-6 R4 wants 90 days minimum for accessible logs;
longer retention via archive). A nightly purge job in a follow-on
PR isn't strictly required for pilot — pilot volumes don't approach
the row-count where unbounded growth matters.

**Backup interaction**: audit_log is in the main DB, so the S1
backup arc (when it runs) covers it. No separate audit-log backup
strategy required.

## Query surface decision (PR β)

**Operator CLI first.** New `tnv audit-log` subcommand modelled on
the existing `tnv audit-dashboard` pattern (`tnv/audit_dashboard.py`)
but querying the SaaS via HTTP, not operator artifacts. Subcommands:
- `tnv audit-log tail --org <slug> [--user <email>] [--n 50]`
- `tnv audit-log query --org <slug> --since <ts> --until <ts>
  [--resource-type <t>] [--action <a>] [--format json|csv]`
- `tnv audit-log show --id <bigserial-id>` for single-event drill-down

Customer-side `/audit` UI in the Next.js frontend: **scoped IN as
PR γ** (owner decision 2026-06-23). Operator CLI in PR β + customer
page in PR γ both ship as part of the audit-logging arc.

## Tests + drift-guards (PR α)

- `test_audit_middleware.py` — unit coverage of `_should_audit`
  policy + extraction logic (synthetic Request/Response)
- `test_audit_log_isolation.py` — multi-tenant: org-A's queries
  don't see org-B's audit entries (mirrors `test_multi_tenant_
  isolation.py` pattern from #159)
- **Drift-guard**: extend `test_multi_tenant_isolation.py`'s
  `KNOWN_ISOLATION_COVERED` set to include the new
  `GET /api/v1/audit-log` route from PR β
- **Drift-guard**: new `test_every_mutating_route_emits_audit`
  walks `app.routes`, sends a synthetic mutation per route, asserts
  exactly one `audit_log` row appears. Catches future routes that
  bypass the middleware (e.g. by raising before middleware runs).

## Open questions — RESOLVED 2026-06-23 by owner before PR α

1. ✅ **Retention**: 90 days, env-configurable via
   `AUDIT_LOG_RETENTION_DAYS` in `app/core/config.py`. Archival job
   NOT in scope for the arc; bump default + add archival when a
   target customer asks for longer.
2. ✅ **Customer-side UI**: scoped INTO the arc as PR γ (was
   originally deferred). See "Query surface" section above.
3. ✅ **Action vocabulary**: VARCHAR(32). Per-route decorator
   overrides for verbs like 'acknowledge' / 'resolve' deferred
   to PR β.
4. ✅ **Failed-auth-attempt logging**: 4xx mutations recorded
   (authenticated user attempted something denied); 401 unauthen-
   ticated (no user context yet) skipped. The audit log is for
   **org-scoped events**; failed-anonymous auth is captured by
   access logs + Sentry instead.
5. ✅ **Metadata field cardinality**: per-route decorator (deferred
   to PR β); PR α ships with empty `extra` dict on every row.

**Implementation deltas from the proposed schema (call out before
review):**

- Column renamed `metadata` → `extra` because `metadata` is a
  reserved name on SQLAlchemy's `Base` (shadows `Base.metadata`).
  Affects the migration AND the model.
- `actor_type='anonymous'` rows from the schema are NOT written —
  un-authenticated 401s skip the record (rationale in #4 above).

## PR breakdown summary

| PR | Title | Scope | LOC | Depends on |
| -- | ----- | ----- | --- | ---------- |
| α | `feat(backend): audit_log table + middleware` | Migration, model, middleware, 27 tests; 185/185 backend suite green | ~600 | this memo merged |
| β | `feat(backend+cli): audit-log query API + tnv saas-audit CLI` | `GET /api/v1/audit-log` + `GET /audit-log/{id}` (admin-only); `tnv saas-audit {tail,query,show}` CLI; 9 backend endpoint tests + 12 CLI tests + drift-guards | ~700 | PR α merged |
| γ | `feat(frontend): customer-side /audit page` | New `/audit` route, table view, 4 filters, pagination, role-gated forbidden state, 5 Playwright e2e tests; openapi.json regenerated | ~450 | PR β merged |

**Arc closed 2026-06-23.** All 3 PRs shipped same day (#166 α, #167 β, #168 γ). The audit log is now end-to-end: middleware writes → backend endpoint reads → operator CLI + customer page consume. NERC-CIP-relevant Tier-S pilot-readiness gap closed.

**Naming deviation discovered during PR β implementation**: the memo
proposed `tnv audit-log` as the CLI command, but `tnv/audit_log.py`
already exists as a load-bearing module (the operator-side JSONL
audit logger used by 9+ tnv modules for flight/ingest/ship events).
Renamed the new CLI to `tnv saas-audit` to disambiguate the surfaces.
Implementation module: `tnv/saas_audit_cli.py`. The launcher now
lists both side-by-side:
- `audit-dashboard` (Status) — operator JSONL per-site
- `saas-audit` (Status) — SaaS backend audit_log (customer-app API mutations)

**Operator→SaaS HTTP wiring** (introduced by PR β, first of its kind
in tnv): stdlib-only via `urllib.request`. Two env vars:
`TERRANOVA_API_URL` (default `http://localhost:8000`) +
`TERRANOVA_API_TOKEN` (Bearer; required at call time; dev mode
accepts `dev-<email>`, prod expects Clerk JWT). Architectural
precedent for future operator-to-SaaS CLIs.

## Cross-references

- [`pilot-readiness-eval-2026-06-23.md`](pilot-readiness-eval-2026-06-23.md) — parent eval; this arc
  implements its Tier-S2 recommendation
- `terranova/CLAUDE.md` — multi-tenancy invariant; audit_log entries
  scope by `organization_id` like every other table
- `tnv/audit_dashboard.py` — operator-side pattern that PR β's CLI
  surface mirrors
- ADR-0025 — substation vertical in scope is what makes NERC
  CIP-relevant audit trail a sales prerequisite, not nice-to-have
- `app/middleware/request_id.py` — provides `request_id` that joins
  audit entries to structlog
- `app/middleware/auth.py` — populates `request.state.user` that
  the audit middleware reads
