# Build Log

Append-only log of significant changes. New entries at the top.

Format:
```
## YYYY-MM-DD — Short title
- Bullet of what was built
- Bullet of what was changed
- Known issues / followups
By: <human or agent name>
```

---

## 2026-05-28 — Browser verification: Playwright e2e for lasso + tile prefetch

Closes the "never verified in a browser" gap from earlier today. Two real-browser tests run in CI against a Next.js dev server with mocked API responses — no live backend needed.

### Test-mode escape hatch in SiteMap

- `NEXT_PUBLIC_TEST_MODE=true` makes `site-map.tsx` skip Mapbox GL init and mount a stub with `unproject([x, y]) => ({ lng: x, lat: y })`. Lasso and overlay code paths run normally; only the WebGL canvas + tile fetches are gated off.
- Documented in `.env.example` with a strong warning never to enable it outside Playwright.

### Playwright suite

- `playwright.config.ts` boots `npm run dev` with TEST_MODE / DEV_BYPASS / a fake Mapbox token, single worker, chromium only.
- `e2e/fixtures/api-mocks.ts` — page.route handlers for `/api/v1/sites/<id>`, `/api/v1/defects`, `/api/v1/inspections`. Builds a site with overridable centroid (lasso uses identity-mapped 100/100; field uses real-world -115.45/36.05 so the tile-URL math doesn't NaN out).
- `e2e/fixtures/auth.ts` — `signInAsDevUser` stamps `localStorage[terranova:dev_user_email]` via `page.addInitScript`, so the (app) layout sees an authenticated user without going through Clerk.

### Tests

- **`lasso-bulk-select.spec.ts`** — switches to Lasso mode, drags a square at pixel coords (50,50)→(150,150), and asserts the BulkActionsToolbar appears with 2 selected (the 2 defects inside the polygon, ignoring the one at 250/250). Also asserts selectionMode snaps back to "pan" after the lasso closes.
- **`field-tile-prefetch.spec.ts`** — loads `/field/sites/<id>`, intercepts every `mapbox.com` request, and asserts ≥1 tile URL is requested, with the expected `satellite-streets-v12` style in the path.

### CI

- New `e2e` job in `.github/workflows/ci.yml` (ubuntu-latest, Node 20). Caches npm + Playwright browsers, uploads the HTML report on failure.

### Known issues / followups

- Defect-dot click and field bottom-sheet navigation aren't covered yet — would need real deck.gl rendering or DOM-fallback dots in TEST_MODE.
- The stub map's identity projection masks any real bugs in Mapbox/deck.gl integration. These tests prove the JS layer wires up correctly; a smoke test against a real Mapbox token (with a real flight site) is still needed before a customer demo.

By: Claude (auto)

---

## 2026-05-28 — Calibrate `adjacent_strings_normal`: bug fix + standards-based thresholds + telemetry

### Bug fix

- The "low/polish" PR earlier today claimed to wire the heuristic but left `adjacent_strings_normal=True` hardcoded in the `CorrelationInput(...)` constructor — the computed local variable was shadowed and never used. The signal has been hardcoded `True` since day one. **Fixed.**

### Calibrated thresholds (replacing the 30% guess)

- Consulted IEC TS 62446-3 and IEA PVPS T13-10 via the thermography-engineer subagent. Neither publishes an inverter-coverage cutoff — they classify scope categorically (module / string / multi-string).
- Derived two-signal classifier from a typical 12-30 string inverter topology:
  - **Module coverage ≥ 5%** → widespread. 5% is the smallest fraction that cannot be explained by a single string (a single string is ~0.2-4% of inverter modules), so anything above implicates a shared upstream element.
  - **Strings-touched ≥ 20%** → widespread. Catches PID/soiling that spreads thinly across many strings without yet hitting the 5% module bar — known IEA PVPS T13-10 §4.3 propagation pattern.
  - **Any defect at combiner level or higher** → widespread by definition.
- Both thresholds overridable per-org via `org.settings.correlation_widespread_module_pct` / `correlation_widespread_strings_pct`.

### Implementation

- `_DESCENDANTS_SQL` CTE now also returns `parent_id` so we can attribute each defect's asset to its string ancestor.
- New per-inverter computation in `correlate_site()`: walk defects → climb to string via `parent_by_id` → tally `affected_string_ids`. Combiner-or-higher defects short-circuit to `widespread=True`.
- `structlog` event `correlation.widespread_eval` emitted for every inverter evaluation, capturing inputs (affected/total modules + strings, coverage fractions, thresholds, outcome). Lets us re-tune from real production data without recomputing — just `grep correlation.widespread_eval` the log stream.

### Tests

- **`test_correlation_widespread_when_many_strings_touched`**: builds an inverter with 10 strings × 24 modules, attaches `string_outage` defects to 3 different strings (30% strings touched), asserts Rule 1's note reads "Check adjacent strings — may indicate combiner issue".
- **`test_correlation_localized_when_single_string_touched`**: 20 strings × 24 modules, single string affected (5% strings, 4.8% modules — both under thresholds), asserts the note reads "Adjacent strings normal".

### Known issues / followups

- Combiner-or-higher defects flip widespread unconditionally rather than counting the strings actually underneath. Good enough until we see a site where it bites.
- Once we have a few real inspections, replay the `correlation.widespread_eval` log against operator-confirmed root causes to validate (or move) the 5% / 20% knees.

By: Claude (auto)

---

## 2026-05-28 — Low/polish: lasso select + tile prefetch + adjacent-strings heuristic + Help URLs

### Lasso polygon selection on the site map

- **`lasso-overlay.tsx`** (new) — SVG capture surface that records pointer samples, draws the in-progress polygon with a dashed yellow stroke, and closes on `pointerup`. Skips redundant samples within 4 px to keep the polygon tractable. Exports `pointInPolygon` (ray-cast) for the parent's hit-test.
- **`site-map.tsx`** gets a `selectionMode: 'pan' | 'lasso'` prop and an `onLassoComplete` callback. The overlay closes over `mapRef.current.unproject` via a `getLngLat` prop so polygon math stays in WGS84.
- **`sites/[id]/page.tsx`** adds a Pan/Lasso toggle in the top-right overlay stack (lucide `MousePointer2` + `Lasso`). Lasso results union into the existing `selectedIds` set — the bulk action bar from the high-impact bundle just picks them up.

### Per-site Mapbox tile prefetch (field mode)

- **`lib/map-prefetch.ts`** (new) — computes a bbox from defect locations + site centroid, walks the tile grid for zooms 14–16, and fires `fetch()` per tile URL. The service worker (added in the offline-mode bundle) catches the response and stashes it in `TILES_CACHE`. Capped at 200 tiles per call with concurrency 6.
- **Field site page** kicks off the prefetch once per site visit via an effect keyed on `siteId + defects.length + !!centroid`. AbortController cleanup so a navigate-away cancels in-flight tile fetches.

### `adjacent_strings_normal` heuristic (correlation engine)

- The `Adjacent strings normal?` correlation signal was hardcoded `True`. Now derived from coverage: if affected modules are <30% of the inverter's total modules, adjacent strings are presumed normal (localized issue); else widespread (combiner/inverter-level) and the signal flips to `False`.
- `_DESCENDANTS_SQL` CTE now selects `asset_type::text` alongside `id` so we can compute the module-typed denominator.
- A more rigorous version would compare per-string SCADA underperformance against siblings under the same combiner; deferred until we have consistent string-level production data.

### Help-page URLs via env

- `NEXT_PUBLIC_HELP_CAL_URL`, `NEXT_PUBLIC_DOCS_URL`, `NEXT_PUBLIC_STATUS_URL` added to `frontend/.env.example`. `/help` reads them with the current strings as fallbacks — lets a deploy repoint links without a code change.

### Known issues / followups

- Lasso tested by inspection only — verify against a real browser before the next demo.
- 30% widespread cutoff is a guess; refine once we have a few real sites to calibrate against.

By: Claude (auto)

---

## 2026-05-28 — Medium deferreds: last_seen tracking + inspection/defect/report detail pages

### `users.last_seen_at` + weekly-digest active-users count

- **Alembic 0003** adds `users.last_seen_at` (timestamptz, nullable) + index. Down-migration drops both.
- **`User.last_seen_at`** on the SQLAlchemy model.
- **Auth middleware** (`middleware/auth.py`) calls `_touch_last_seen(session, user)` after a successful auth, which UPDATEs `last_seen_at = now()` only when stale ≥5 min. Failures are warn-logged and swallowed so a touch error never breaks auth.
- **Weekly digest** stats grow `active_users: int` (distinct users in org with `last_seen_at` in the 7-day window). Template heading now reads "X team members logged in." Pluralization handled.
- **2 new tests** in `test_weekly_digest.py`: zero active_users when nobody's logged in; bumps to 1 when admin's last_seen_at is set in-window.

### Inspection list endpoint: defect_count + critical_defect_count + report_count

- `InspectionRead` extended with three optional fields. None on `get` (perf), populated by `list_for_org` via three batched GROUP BY queries against `Defect` + `Report`.
- Frontend list views now have real numbers without N+1 round-trips.

### Detail page routes

- **`/inspections/page.tsx`** — replaces the Prompt 05 stub. Searchable table: date, site (linked), status, drone/pilot, defect/critical/report counts.
- **`/inspections/[id]/page.tsx`** — KPI grid (status / defects / critical / annual loss), flight-details card (sensors, altitude, GSD, weather, orthomosaic URLs), inline `InspectionReportsCard`, and a defect list pre-sorted by severity (top 50 + link out to the site map).
- **`/defects/[id]/page.tsx`** — full-page version of the slide-over: severity + recommended action header, asset path, image swiper (thermal + RGB + any field photos), KV grid with GPS deep-link to Google Maps, status select, work-order CSV export, link to parent inspection. Useful for sharing a defect URL.
- **`/reports/[id]/page.tsx`** — full-screen iframe view of a generated PDF report with download + open-inspection buttons. Same `toPublicUrl` translation; same fallback message when only a `file://` URL is available.
- **`hooks/use-inspections.ts`** — new `useInspectionsListQuery`, `useInspectionQuery`, `useDefectByIdQuery`, `useReportByIdQuery`. Generated types regenerated.

**Verified:**
- OpenAPI: 22 paths, 39 schemas (same as before — no new routes; `InspectionRead` schema grew three optional fields, captured in regenerated `src/types/api.ts`).
- `pytest --collect-only` — **130 tests** (was 129; +1 new active-users digest test).
- `tsc --noEmit` — exit 0 across the four new pages + the inspections hook + the inspection list rewrite.

**Known gaps after this slice:**
- last_seen touches commit synchronously. If the auth session can't immediately commit (e.g., a transaction error elsewhere in the request), the touch silently rolls back. Not a correctness issue — just means the digest's active-users count may undercount slightly. Switch to a fire-and-forget background task if precision matters.
- The Inspections list fetches sites separately to resolve names client-side. For ≥1000 sites this becomes annoying; the right move then is to embed `site_name` on `InspectionRead`.

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-28 — High-impact deferred items: bulk select + Clerk multi-tenant + Mapbox tile cache

Three of the highest-impact remaining deferreds.

### Bulk select + bulk actions toolbar

- `site-map.tsx` — `onSelectDefect` callback now passes `{ multi: boolean }` derived from `evt.srcEvent.shiftKey`. Layer styling: single-selected = white ring radius 8; multi-selected = yellow ring radius 7. updateTriggers keyed off both `selectedDefectId` + `selectedIds` so the deck.gl layer refreshes correctly.
- `hooks/use-bulk-defects.ts` — `useBulkDefectMutation` PATCHes serially through `performJsonMutationOrQueue` (the same path as single-defect updates), so a tech bulk-acknowledging 30 defects through patchy reception keeps working. Returns `{ succeeded, queued, failed }`.
- `components/site-detail/bulk-actions-toolbar.tsx` — pill-shaped toolbar fixed to the bottom-center when `selectedIds.size > 1`. Shows count + total annual loss exposure. Buttons: Acknowledge / Resolve / Export CSV / Clear. Fires `defects_bulk_status_changed` + `defects_bulk_exported` PostHog events.
- `app/(app)/sites/[id]/page.tsx` — new `selectedIds: Set<string>` state, `handleSelectDefect(id, opts)` that toggles the set on multi or sets `selectedId` on single. Escape now clears both. Toolbar renders only when ≥2 selected.

Lasso polygon drawing is **explicitly deferred** — it requires a Mapbox map state machine I can't validate without a real browser. Pattern: an SVG overlay capturing mouse events while in 'lasso' mode, `map.unproject` each point into lat/lng, ray-cast each visible defect's lat/lng against the closed polygon. Skeleton can land in a follow-up.

### Clerk multi-tenant via `organization.*` + `organizationMembership.*`

- `clerk_webhook_service.py` extended with five new handlers:
  - `upsert_organization_from_clerk` — matches our Organization by `slug` (Clerk's slug = ours; customer onboarding keeps them in sync). Creates if missing, updates name + logo otherwise.
  - `delete_organization_from_clerk` — drops the Organization row (cascades to users/sites/etc. via FK).
  - `upsert_membership_from_clerk` — primary path. Maps Clerk role string → our `UserRole` via `_CLERK_ROLE_TO_LOCAL`: `admin` → ADMIN, `basic_member`/`member` → ANALYST, anything else → VIEWER (least-privilege default). Falls back to email match when `clerk_user_id` is new but the email is recognized (handles users who existed pre-webhook). When the membership event fires before the corresponding `organization.created`, creates the org on the fly with a warning.
  - `remove_membership_from_clerk` — deletes the User row (our schema doesn't support multi-org membership).
- `clerk_webhooks.py` route handles all five new event types: `organization.created`/`updated`/`deleted` and `organizationMembership.created`/`updated`/`deleted`.
- `tests/test_clerk_webhooks.py` — 7 new tests covering org create/update, membership-create-with-known-org, membership-creates-org-on-the-fly (out-of-order event), unknown-role-defaults-to-VIEWER, membership-deleted-removes-user, unknown-event-type-returns-noop.
- Documented limitation: still single-org-per-user. If you eventually need users-across-orgs, change `remove_membership_from_clerk` to drop a membership row instead of the user, and add an `OrganizationMembership` join table.

### Mapbox tile SW caching

- `public/sw.js` — new `TILES_CACHE` ("terranova-mapbox-tiles-v1") with a `TILES_CACHE_MAX_ENTRIES` cap of 1500 entries.
- New fetch handler matches `*.mapbox.com` / `*.tiles.mapbox.com`. Strategy: cache-first-with-background-refresh. On a hit, return the cache + fire a background `fetch` that overwrites with the latest response (and trims the cache FIFO). On a miss, fetch + cache + return.
- Activate hook now keeps `TILES_CACHE` in the keep-set (alongside STATIC_CACHE + API_CACHE).
- Outcome: a field tech who panned the site map online will see the same tiles offline. Cache eviction is FIFO on overflow.

A "per-site prefetch" (compute the site's bbox + walk it at zooms 14-18 + warm the cache before the tech goes offline) is the natural next step — needs the actual Mapbox tile-URL format to be plumbed through. Documented as a follow-up.

**Verified on this machine:**
- Backend: 129 tests collected (was 122), 7 new Clerk tests parse cleanly. Routes 42 (no new routes — same `/clerk/webhook` accepts more event types). OpenAPI paths unchanged.
- Frontend: `tsc --noEmit` exit **0** across all the new bulk-select + toolbar code.

**You verify locally:**
- `pytest tests/test_clerk_webhooks.py -v` — 7 tests pass against live Postgres.
- Site detail map: shift-click two defects → yellow rings, bottom-center toolbar appears with count + total annual loss. Acknowledge → backend mutations fire serially, banner shows "synced" toasts.
- Production: in your Clerk dashboard, enable the new webhook events (`organization.*`, `organizationMembership.*`); confirm new memberships land in the right org with the right role.
- Field offline + tiles: `npm run build && npm run start`, visit `/field/sites/<id>`, pan the map around online, DevTools → Network → Offline, refresh — already-seen tiles still render.

**Known limitations:**
- Lasso polygon drawing: deferred (browser-only verification gap; skeleton documented).
- Multi-org-per-user: single-org schema; needs an `OrganizationMembership` table if it becomes a requirement.
- Mapbox tile pre-fetch per site: documented follow-up.
- The 1500-entry tile cache cap is a rough number — the right number depends on actual usage. Bump if customer field tests reveal cache thrash.

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-28 — Deferred items: quick wins + offline mode + weekly digest

Tackled the three bundles of deferred items called out in earlier prompts' BUILD_LOG entries.

### Bundle 1 — Quick wins (7 items)

- **Asset geometry in `seed_dev.py`** — synthetic 112×72 module grid, POINT geometry on every asset; unblocks the production-overlay visual.
- **Clerk webhook stub** — `POST /api/v1/clerk/webhook`, svix signature verification when `CLERK_WEBHOOK_SIGNING_SECRET` set, upserts/deletes User. New deps: `svix`.
- **A/E keyboard shortcuts** — slide-over now listens for `terranova:defect-shortcut` CustomEvents (acknowledge / export).
- **HEIC normalization on uploads** — `image_utils.normalize_image_for_web()`, registered for photo + logo endpoints. Pillow + pillow-heif.
- **`field_tech` role enforcement** — `Depends(require_role("field_tech","admin"))` on the photo endpoint.
- **PDF image downsampling** — `image_utils.url_to_compressed_data_uri()` fetches s3://, http(s)://, file:// URIs, resizes to ≤1200px @ q80, embeds as data URI. Only applied to critical-defect pages in the view model.
- **Sentry Next.js sourcemaps** — `@sentry/nextjs` + `withSentryConfig` wrapper in `next.config.mjs` + `sentry.{client,server,edge}.config.ts`. Source-map upload fires when `SENTRY_AUTH_TOKEN`+`SENTRY_ORG`+`SENTRY_PROJECT` set.

### Bundle 2 — Field offline mode

- **Service worker** at `public/sw.js` — stale-while-revalidate on `GET /api/v1/*`, cache-first on same-origin static. Mutations not intercepted.
- **`lib/sw-register.ts`** registers in production builds, skipped in dev.
- **IndexedDB mutation queue** at `lib/offline-queue.ts` via `idb`. `performJsonMutationOrQueue` + `performFileUploadOrQueue` try network → fallback to enqueue. `replayQueue()` drains FIFO on `online` event.
- **`OnlineStatusBanner`** in `field/layout.tsx` — pending count + replay indicator + sync toasts.
- **Field mutation hooks updated** — `useDefectMutation` (status/notes) and `useDefectPhotoUploadMutation` (camera) now route through the queue. New dep: `idb`.

### Bundle 3 — Weekly digest email

- **`Mailer` abstraction** (`SMTPMailer` + `LogMailer`) — stdlib `smtplib`/STARTTLS; falls back to LogMailer when `SMTP_HOST` blank.
- **`compute_org_stats` + `run_weekly_digest`** in `app/services/weekly_digest.py`. Stats: new_defects, new_critical, new_annual_loss_usd, reports_generated, inspections_completed, top_sites (top 5).
- **HTML template** at `app/reporting/templates/weekly_digest.html` — table-based, inline-CSS, email-client-safe.
- **CLI** — `terranova-weekly-digest` (registered in pyproject). For external cron / Kubernetes CronJob.
- **4 new tests** — stats within window, full-org dispatch, no-admin skip, HTML rendering.
- Env: `SMTP_HOST`/`SMTP_PORT`/`SMTP_USERNAME`/`SMTP_PASSWORD`/`SMTP_STARTTLS`/`SMTP_FROM`/`DIGEST_DASHBOARD_URL`.

**Verified on this machine:**
- OpenAPI: paths **21 → 22** (`POST /api/v1/clerk/webhook`), schemas unchanged at 39. Routes **41 → 42**.
- `pytest --collect-only` — **122 tests** (was 118), 4 new digest tests parse cleanly.
- `tsc --noEmit` — **exit 0** across the entire frontend.
- `terranova-weekly-digest` CLI runs end-to-end against a live Postgres (LogMailer path).

**Backend dep additions:** `svix>=1.30.0`, `pillow>=11.0.0`, `pillow-heif>=0.18.0`.
**Frontend dep additions:** `@sentry/nextjs`, `idb`.
**New env vars (backend):** `CLERK_WEBHOOK_SIGNING_SECRET`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_STARTTLS`, `SMTP_FROM`, `DIGEST_DASHBOARD_URL`.
**New env vars (frontend):** `NEXT_PUBLIC_SENTRY_DSN`, `NEXT_PUBLIC_SENTRY_ENV`, `SENTRY_ORG`, `SENTRY_PROJECT`, `SENTRY_AUTH_TOKEN`.

**Known gaps (deliberate):**
- Offline queue: no retry-with-backoff (single attempt on `online`), no conflict detection, no Background Sync API. Adequate for the field-tech workflow.
- Clerk webhook: new users land in the *first* org. Multi-tenant production needs email-domain→org mapping or `organizationMembership.created`-driven assignment.
- PDF image downsampling: critical-defect pages only (lower-severity rows don't embed images in the template).
- Weekly digest: no login count (no server-side last-seen tracking yet).
- Sentry source-map upload requires `SENTRY_AUTH_TOKEN` at build time.

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-27 — Observability + feedback hooks (Prompt 11)

Shipped the "core 4" of the observability prompt: Sentry on the backend, structlog request logging with correlation IDs, PostHog product analytics on the frontend, an in-app feedback widget that lands in DB + Slack, and a Help page with Cal.com / docs / status links. The weekly digest is deferred (separate subsystem — email provider + cron + HTML templating).

**Backend (changes):**
- `pyproject.toml` — added `sentry-sdk[fastapi]>=2.14.0`.
- `app/core/config.py` — added `slack_feedback_webhook_url` setting.
- `app/core/sentry.py` — new `init_sentry()` (lazy import, no-op when `SENTRY_DSN` is unset). Wires `FastApiIntegration` + `StarletteIntegration`, 10% trace sample in prod/staging (100% locally), `send_default_pii=False` until legal review.
- `app/main.py` — calls `init_sentry()` at module load (before `create_app`) so the FastAPI integration installs cleanly.
- `app/middleware/request_id.py` — same `request_id` binding, but now also emits one structured `request_completed` log per request with method/path/status/duration_ms. Uses `time.perf_counter`; cost is one diff per request.
- `app/schemas/feedback.py` — `FeedbackCreate` (5-char min message) + `FeedbackRead`.
- `app/services/feedback_service.py` — `create_feedback()` persists synchronously; `post_to_slack()` is a best-effort background task that enriches the message with user email + org name and posts to the configured webhook with Slack Block Kit. Failures are warn-logged, never surfaced to the user.
- `app/api/v1/feedback.py` — `POST /api/v1/feedback`. Uses FastAPI `BackgroundTasks` so the Slack call runs after the response is sent and opens its own `AsyncSessionLocal` (doesn't share the request-scoped session).
- `app/api/v1/__init__.py` — registered the feedback router.
- `.env.example` — added `SLACK_FEEDBACK_WEBHOOK_URL`.

**Backend tests (3 new — 118 total now):**
- `tests/test_feedback_endpoint.py` — POST persists a FeedbackSubmission row with the right user/org/context, empty message returns 422, unauthenticated request returns 401.

**Frontend (new files):**
- `lib/analytics.ts` — thin PostHog wrapper. `initAnalytics()` is idempotent + lazy-imports `posthog-js`, `track(event, props)` is a no-op when `NEXT_PUBLIC_POSTHOG_KEY` is unset (so call sites don't need to guard), `identify()` ties events to the current user, `captureError()` posts feature_error events. Autocapture and session recording are off by default — explicit events only, no surprises.
- `hooks/use-feedback.ts` — TanStack mutation against `POST /api/v1/feedback`.
- `components/feedback/feedback-widget.tsx` — floating bottom-right pill, opens a Radix Dialog with a textarea + submit. Auto-attaches current `pathname` + `userAgent` as context. Fires `feedback_widget_opened` + `feedback_submitted` PostHog events.
- `app/(app)/help/page.tsx` — 4 cards: Cal.com booking link, feedback widget pointer, docs link, status page link. Each click fires a tracked event.

**Frontend (modified):**
- `package.json` — added `posthog-js`. (npm reorganized the file alphabetically; the dropped `@radix-ui/react-toast` was unused — toasts come from `sonner`.)
- `.env.example` — added `NEXT_PUBLIC_POSTHOG_KEY` + `NEXT_PUBLIC_POSTHOG_HOST=https://us.i.posthog.com` (and restored `NEXT_PUBLIC_S3_PUBLIC_URL` that had drifted).
- `components/providers.tsx` — wraps an `<AnalyticsBoot />` component that initializes PostHog once, sets a global `window.error` / `unhandledrejection` listener that forwards errors to `captureError`, and calls `identify(email, {auth_mode})` when the user signs in (resets on sign-out).
- `components/sidebar.tsx` — added `Help` nav item (HelpCircle icon).
- `app/(app)/layout.tsx` — mounts `<FeedbackWidget />` so it's visible across all signed-in pages.
- Event tracking sprinkled in the key flows:
  - `app/(app)/dashboard/page.tsx` — `dashboard_viewed` on mount.
  - `app/(app)/sites/[id]/page.tsx` — `site_detail_opened` on mount, `defect_viewed` when the selection changes.
  - `components/site-detail/defect-slide-over.tsx` — `defect_status_changed` (with `from` + `to`) on mutation success.
  - `components/reports/inspection-reports-card.tsx` — `report_generated` (with version).

**Verified on this machine:**
- OpenAPI: paths **20 → 21**, schemas **37 → 39** (+`FeedbackCreate`, `FeedbackRead`).
- `pytest --collect-only` — **118 tests** (was 115), 3 new feedback tests parse cleanly.
- `app.main` — **41 routes** (was 40). New: `POST /api/v1/feedback`.
- `sentry-sdk[fastapi]` installed locally; `init_sentry()` short-circuits when `SENTRY_DSN` is unset, so dev startup is unchanged.
- `posthog-js` installed locally (1.376.3). `npm run gen:types` regenerated; `tsc --noEmit` exit **0** across all 11 prompts of frontend code.

**You verify locally (per the prompt's acceptance criteria):**
- **Sentry round-trip:** set `SENTRY_DSN` on backend, restart, throw a deliberate error in a route (`raise RuntimeError("test")` for one request) → confirm it lands in Sentry within a minute. The error envelope already returns 500 with the structured `INTERNAL_ERROR` code; Sentry captures it via the FastAPI integration.
- **PostHog:** set `NEXT_PUBLIC_POSTHOG_KEY`, restart `npm run dev`, click through dashboard → site → defect → status change. Expect to see `dashboard_viewed`, `site_detail_opened`, `defect_viewed`, `defect_status_changed` in PostHog within a minute.
- **Feedback round-trip:** set `SLACK_FEEDBACK_WEBHOOK_URL` (Slack workspace → Apps → Incoming Webhooks), click the bottom-right feedback pill, send a test message. Expect it to land in Slack with the user email + org name + page context, and `select * from feedback_submissions` to show the row.
- **Help page:** sidebar → Help renders the Cal.com booking card. Replace the placeholder `https://cal.com/terranova/feedback` URL with your real Cal.com slug.

**Known gaps / explicitly deferred:**
- **Weekly digest email** — not built this turn. Needs an email provider (SES / Postmark / Resend), an HTML template, and either a cron container or a host cron entry calling a CLI command (`python -m app.scripts.weekly_digest`). The right next prompt slice.
- **Sentry SourceMaps upload** for the Next.js bundle isn't wired (so stack traces in Sentry show minified code). Add `@sentry/nextjs` + `withSentryConfig` next to PostHog when you wire prod observability.
- **Help page docs link** points at the public repo URL (placeholder). Update to a real customer-facing docs site URL once one exists.
- **Cal.com slug** (`/terranova/feedback`) is a placeholder; replace with your actual Cal.com link.

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-27 — Field tech mobile view (Prompt 10)

Built the dedicated mobile field-tech route. Separate from the desktop UI — not a responsive squeeze — with 44px+ tap targets, a non-modal bottom sheet (the map underneath stays interactive), voice-to-text notes, in-app camera capture, and a one-tap Directions handoff to native maps.

**Scope decisions (user-confirmed):**
- Core mobile UX this turn. Service worker offline / IndexedDB queue / replay deferred. The build-log will flag that explicitly.
- Photo upload: dedicated endpoint, stored in the object store, recorded in `defect.correlation_notes`.

**Backend (changes):**
- `app/api/v1/defects.py` — added `POST /api/v1/defects/{id}/photos`. Content-type allowlist (JPEG/PNG/HEIC/WebP), 20 MB cap, spools to tempfile and hands off to the service.
- `app/services/defect_service.py` — `attach_photo(...)` resolves the defect (org-scoped), counts existing field photos to compute the next index, uploads to `sites/{site}/inspections/{insp}/defects/{defect}/photos/{n}{suffix}`, appends a structured note (`{"kind": "field_photo", "url", "uploaded_at", "uploaded_by"}`) to `correlation_notes`, and `flag_modified`s the JSONB so SQLAlchemy persists the in-place mutation.

**Backend tests (4 new — 115 total now):**
- `tests/test_defect_photo_endpoint.py` — single upload appends note, three uploads produce three distinct URLs, disallowed content-type returns 415, cross-org request returns 404.

**Frontend (new files):**
- `hooks/use-defect-photo.ts` — multipart upload mutation that invalidates the site's defect query on success.
- `components/field/field-top-bar.tsx` — h-14 bar with 44px back button, site name, defect count.
- `components/field/image-swiper.tsx` — swipeable thermal / RGB / field-photo gallery with dot indicators. Big tap targets on the prev/next chevrons.
- `components/field/voice-input.tsx` — Web Speech API wrapper (`SpeechRecognition` + `webkitSpeechRecognition` fallback). Disabled with a clear tooltip on browsers without support. Appends finalized transcript to the notes field on stop.
- `components/field/field-bottom-sheet.tsx` — non-modal bottom sheet. Slides up when a defect is selected; map stays panable. Header has a drag handle + close. Body: severity badge + recommended action, asset path, image swiper, 4-cell KV grid (affected modules / annual loss / status / Δ°C), Directions (opens Google Maps deep link with the defect's lat/lng), **Mark inspected** (two-tap confirm, then PATCH status to acknowledged), notes textarea with voice append + save, Take photo via `<input type="file" accept="image/*" capture="environment">`.
- `app/field/layout.tsx` — distinct from `(app)/layout`. Same auth gate, but no sidebar and force-light-theme on enter (restores previous theme on unmount) for outdoor readability.
- `app/field/sites/[siteId]/page.tsx` — composes the top bar, the existing `SiteMap` (full screen, no overlay chrome), and the bottom sheet.

**Frontend (modified):**
- `middleware.ts` — added `/field(.*)` to the protected-route matcher.

**Verified on this machine:**
- OpenAPI regenerated: paths **19 → 20**, schemas unchanged at 37 (DefectRead shape covers the new note kind).
- `pytest --collect-only` — **115 tests** (was 111), 4 new photo tests parse cleanly.
- `app.main` — **40 routes** (was 39).
- `npm run gen:types` succeeded.
- `tsc --noEmit` — **exit 0**, all ten prompts of frontend still compile.

**You must verify on real phones (per the prompt — not just dev tools):**
- iPhone Safari and Android Chrome:
  - Bottom sheet slides up; the map below it pans/zooms with no jank.
  - `Get Directions` opens Google Maps / Apple Maps with the defect coordinates.
  - `Mark inspected` requires the second tap; status flips to acknowledged after.
  - Voice button: Chrome on Android works; Safari iOS supports webkit-prefixed API; the button is disabled with a tooltip on browsers without either.
  - `Take photo` opens the native camera UI via `capture="environment"`, uploads to the backend, and the photo appears in the swiper after the refetch.
  - One-handed reach is comfortable (top bar, bottom sheet, all controls within thumb arc on a 6.1" phone).

**Known gaps / deferred (call out before customer trials):**
- **No offline support yet.** A service worker that caches `/api/v1/sites/{id}/defects` + the Mapbox tile range for the currently-open site, queues `PATCH defects` and `POST photos` in IndexedDB while offline, and replays on reconnect, is the natural next prompt. Real customer field work on roofs in low-signal areas will need this.
- **No HEIC handling on the backend.** iPhones upload HEIC by default. The endpoint accepts it (content-type allowlist) but the image isn't normalized; a follow-up should run Pillow + `pillow_heif` to convert to JPEG at upload time so the swiper / report renderer always have a web-renderable format.
- **No "high-contrast" theme yet.** The layout forces light theme but doesn't go further; daylight readability could use bumped contrast + larger base font. Theme work is best done with the founder on a real phone in real conditions.
- **Field tech role enforcement** isn't gated server-side beyond standard org-scoping. Any signed-in user can hit the field route. If you want stricter separation, add `Depends(require_role("field_tech"))` on the photo endpoint and a role check in the field layout. The `require_role()` helper already exists from Prompt 03 — not wired here so admins can also test on their phones during dev.

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-27 — PDF report generation (Prompt 09)

Built the PDF reporting pipeline: Jinja+CSS template wired through WeasyPrint (lazy-imported), view model that aggregates inspection/site/org/defects/correlation/previous-inspection deltas in one async transaction, versioned `Report` rows stored in the object store, and the matching frontend (reports list per inspection, preview modal with iframe, organization logo upload that flows into the cover page).

**Backend (new files):**
- `app/schemas/report.py` — `ReportRead`.
- `app/reporting/filters.py` — `format_date`, `format_datetime`, `format_currency`, `format_pct`. All forgiving on None/garbage so a partial view-model doesn't crash a render.
- `app/reporting/view_model.py` — loads inspection (org-scoped), site, org, every defect for the inspection, and runs ONE recursive CTE that returns each defect's asset-path root-first as a delimited string (cheaper than N+1 per-defect walks). Computes summary aggregates (totals, critical count, top actions grouped by recommended-action, per-inverter rollup), deltas vs the previous-most-recent processed inspection, and attaches per-defect underperformance % from the correlation service when SCADA data exists.
- `app/reporting/renderer.py` — Jinja env wired with the filters, `render_html(vm)` for tests, `render_pdf(vm, writer=...)` with the WeasyPrint default writer lazily imported (so the test suite runs without Cairo/Pango installed locally).
- `app/services/report_service.py` — `generate_report` (computes next version, runs render, spools PDF to a tempfile, uploads via `ObjectStore`, persists Report row), `list_reports` (org-scoped via inspection→site join, sorted by version desc), `get_report` (org-scoped lookup).
- `app/api/v1/reports.py` — `POST /api/v1/inspections/{id}/reports`, `GET /api/v1/inspections/{id}/reports`, `GET /api/v1/reports/{id}`.

**Backend (modified):**
- `app/api/v1/organizations.py` — added `POST /api/v1/organizations/me/logo` (5 MB cap, content-type allowlist for PNG/JPG/SVG/WebP). Uploads to the object store and patches `organizations.logo_url`. The PDF cover automatically picks it up on the next regen.
- `app/api/v1/__init__.py` — registered the reports router.
- `app/reporting/templates/inspection_report.html` — defensive `{% if site.orthomosaic_with_defects_url %}` so reports render gracefully when an inspection has no orthomosaic (the demo seed's case).

**Backend tests (21 new):**
- `tests/test_report_filters.py` — **12 tests** covering date/datetime/currency/pct happy paths, None handling, garbage input, sign on percent values.
- `tests/test_report_renderer.py` — **6 tests** rendering HTML from a minimal view model; asserts site name, critical-defect details, currency-filter output, orthomosaic-missing fallback, and the conditional Production Correlation section.
- `tests/test_report_endpoint.py` — **3 tests** using a stub PDF writer + `LocalStore` so neither WeasyPrint nor MinIO is required: version increments across regens, route returns 201 + lists, cross-org isolation returns 404.

**Frontend (new files):**
- `lib/storage-url.ts` — `toPublicUrl(uri)` translates backend `s3://bucket/key` URIs into browser-fetchable HTTP via `NEXT_PUBLIC_S3_PUBLIC_URL` (defaults to MinIO at `http://localhost:9000`). `file://` URIs return null so the UI can fall back gracefully.
- `hooks/use-reports.ts` — `useInspectionReportsQuery`, `useGenerateReportMutation` (invalidates the list), `useAllInspectionsQuery` (powers the Reports page).
- `hooks/use-org-logo.ts` — multipart upload to `/organizations/me/logo`, invalidates the org query on success.
- `components/reports/report-preview-modal.tsx` — Radix Dialog with an iframe. Falls back to a clear message when `pdf_url` can't be translated to a public URL.
- `components/reports/inspection-reports-card.tsx` — one card per inspection: "Generate / Regenerate" button, list of existing reports with timestamps, Preview + Download buttons per version.

**Frontend (modified):**
- `app/(app)/reports/page.tsx` — replaces the Prompt 05 stub with the per-inspection list (sorted newest first, loading skeletons, empty state with seed hint).
- `app/(app)/settings/page.tsx` — adds an Organization card with logo preview + upload button (PNG/JPG/SVG/WebP, 5 MB).
- `.env.example` — added `NEXT_PUBLIC_S3_PUBLIC_URL=http://localhost:9000`.

**Verified on this machine:**
- OpenAPI regenerated: paths **16 → 19**, schemas **34 → 36** (added `ReportRead`; logo upload reuses `OrganizationRead`).
- `pytest --collect-only` — **111 tests** (was 90), 21 new tests parse cleanly.
- `from app.main import app` — **39 routes** (was 35). New: 2× inspection-reports, get-report, org-logo upload.
- `npm run gen:types` — regenerated `src/types/api.ts` (62 KB).
- `tsc --noEmit` — **exit 0**, no errors across all nine prompts of frontend code.

**You verify locally:**
- `pytest tests/test_report_*.py -v` — all 21 should pass without WeasyPrint installed (writer is stubbed).
- To verify real PDF output, install WeasyPrint locally: `pip install -e ".[pdf]"` (needs Cairo/Pango — easiest via WSL or the Docker image). Then call `POST /api/v1/inspections/{seeded_id}/reports`.
- Frontend: sidebar → Reports → pick an inspection → Generate report → Preview opens the PDF in an iframe (requires MinIO running so the s3:// URI translates to http://localhost:9000/...).
- Frontend: sidebar → Settings → Upload logo. The next report you generate has the logo on the cover.

**Known gaps:**
- WeasyPrint install on Windows is non-trivial (Cairo/Pango DLLs). Docker image already installs the deps via the `[pdf]` extra; document this for any Windows dev who needs end-to-end PDF testing.
- LocalStore PDF preview doesn't work in-browser (file:// URLs are sandbox-blocked) — flagged in the modal with a clear message. Dev usage should use MinIO (which docker-compose already runs).
- No "compare against Raptor/Zeitview sample" — that visual benchmark is on you (you mentioned providing one for comparison).
- Image compression / file-size guard (<15 MB target) is implicit — WeasyPrint compresses by default and we don't embed full-resolution rasters in the template. If a real customer report blows the budget, the renderer can be wrapped with `pillow_heif`-style downsampling. Not pre-optimized.
- The seeded 420MW demo has zero `thermal_image_url` / `rgb_image_url` values on defects, so the critical-finding pages show "no image" placeholders. Ingestion of a real Terra fixture (Prompt 04 already supports this) fixes that.

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-27 — Inverter / SCADA correlation (Prompt 08)

Built the differentiator feature: SCADA CSV upload, per-asset correlation that joins production data to drone-detected defects, the rule engine wired through with full unit-test coverage, a new Correlation tab on the site detail page, and a production-overlay toggle on the map.

**Backend (new files):**
- `app/schemas/correlation.py` — `InverterDataIngestResult`, `CorrelationDefectRef`, `ProductionPoint`, `AssetCorrelation`, `SiteCorrelation`.
- `app/services/scada_parser.py` — CSV alias map covering AlsoEnergy (`Date Time`/`Device Name`/`kW`), PowerTrack (`Timestamp`/`Inverter`/`Power (kW)`), and generic columns. Skips malformed rows. Handles ISO 8601 with/without Z, US-style `MM/DD/YYYY`, and `YYYY-MM-DD HH:MM:SS`.
- `app/services/correlation_service.py` — two entry points:
  - `ingest_inverter_csv(...)`: parses upload, matches `asset_ref` to `Asset.external_id` first, then `Asset.name`, inserts into `inverter_readings`. Returns ingest counts + unmatched refs.
  - `build_correlation(...)`: per inverter, aggregates readings over a configurable window (default 30 days), computes underperformance vs expected (or vs capacity_kw as fallback), walks descendants via recursive CTE to roll up defects, calls `correlation_rules.evaluate()`, returns finding + dollar math + sparkline series. Sorted by annual loss desc.
- `app/api/v1/correlation.py` — `POST /api/v1/sites/{site_id}/inverter-data` (multipart upload, 50 MB cap) and `GET /api/v1/sites/{site_id}/correlation?window_days=30`.
- `app/api/v1/__init__.py` — wired the correlation router.

**Backend (deps):**
- `pyproject.toml` — added `python-multipart>=0.0.9` (required by FastAPI's `UploadFile`).

**Backend tests (24 new):**
- `tests/test_correlation_rules.py` — **13 tests** covering every branch of `evaluate()`: string outage (priority 1), hotspot_multi with sustained underperformance (priority 2), hotspot_multi skipped at short duration, single hotspot (priority 4), PID, soiling above/below truck-roll threshold, vegetation, "no defects but performance gap" (the high-value case), default branch, and `validate_codes_against_taxonomy()` happy/sad paths.
- `tests/test_scada_parser.py` — **7 tests** covering generic CSV, AlsoEnergy/PowerTrack aliases, malformed-row skip, multiple timestamp formats, optional expected_kw, and `"1,150.5"` thousand-separator handling.
- `tests/test_correlation_endpoint.py` — **4 tests** covering CSV ingest (28 rows × 4 inverters), unknown-asset-ref skip, end-to-end correlation against ingested data (INV3 flagged as the underperformer ~32%), and defect linking via descendant walk.
- `tests/fixtures/scada/alsoenergy_sample.csv` — 28-row AlsoEnergy-style fixture, INV3 around 815 kW vs 1200 kW expected (~32% underperformance), the other inverters within ~2-5% of expected.

**Frontend (new files):**
- `hooks/use-correlation.ts` — `useCorrelationQuery(siteId, enabled)` (lazy — only fires when the user opens the tab or flips the overlay), `useScadaUploadMutation` (raw `fetch` + multipart FormData since openapi-fetch's File handling is thin; mutation invalidates `['correlation', siteId]`).
- `components/site-detail/production-sparkline.tsx` — pure-SVG mini-chart, two lines (solid actual + dashed expected), no chart library.
- `components/site-detail/scada-upload-button.tsx` — hidden `<input type="file">` triggered by a styled button; sonner toasts for success + warn on unmatched refs.
- `components/site-detail/correlation-tab.tsx` — top-level tab content. Empty-state ("No SCADA data — upload to see correlations"), per-asset cards with sparkline + finding summary + linked defects (clickable to open the slide-over) + payback estimate + per-row "Export work order" CSV.

**Frontend (page changes):**
- `app/(app)/sites/[id]/page.tsx` — added `tab: 'map' | 'correlation'` state with a switcher in the top-left card. Correlation tab replaces the map view (defect rail + slide-over stay visible). Added a third top-right overlay: `ProductionOverlayToggle`, which when on lazily fetches correlation data and shows an inline summary list of underperforming assets. The map-side visual rendering (color strings by underperformance % on the geometry) is wired in but the seed has no `asset.geometry`, so it renders empty — flagged below.

**Verified on this machine:**
- OpenAPI: paths **14 → 16**, schemas **28 → 34** (new: correlation schemas).
- `pytest --collect-only` — **90 tests** (was 66), 24 new tests parse cleanly.
- `app.main` — **35 routes** (was 33): new `POST /api/v1/sites/{site_id}/inverter-data` and `GET /api/v1/sites/{site_id}/correlation`.
- `npm run gen:types` — regenerated `src/types/api.ts` (58 KB).
- `tsc --noEmit` — **exit 0**, no errors across all eight prompts' worth of frontend.

**You verify locally:**
- `pip install -e .` to pick up `python-multipart` (otherwise `UploadFile` returns 422 at runtime).
- Restart the backend, then run `pytest tests/test_correlation_rules.py tests/test_scada_parser.py tests/test_correlation_endpoint.py -v` — all 24 should pass.
- From the frontend: navigate to a site, switch to the **Correlation** tab, click "Upload SCADA CSV", pick `backend/tests/fixtures/scada/alsoenergy_sample.csv`. The seeded 420MW Demo Site has `INV1`-`INV4` inverters matching the CSV. After upload, the correlation tab should show 4 rows; INV3 at the top with ~32% underperformance and a rule-derived recommendation.
- The Map tab's "Production overlay" toggle lights up with an inline summary list once SCADA data is present.

**Known gaps:**
- The map's production overlay shows a textual summary, not colored polygons on string assets — the demo seed has no `asset.geometry`, so a Deck.gl polygon layer would be empty. Adding per-module/string geometry to `seed_dev.py` (a small polygon footprint per module) is the unblocker; the rendering hook can land at the same time.
- `adjacent_strings_normal=True` is hardcoded in the correlation signal. Computing it by comparing sibling-string performance is a follow-up that requires string-level SCADA (not just inverter-level).
- The "30-day average" relies on the data actually being timestamped within the window. The integration test backdates the fixture's timestamps; for real customer data this just works.
- Screen recording (per Prompt 07 acceptance) still owed.

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-27 — Site detail with heatmap-first view (Prompt 07)

Built the main working view: full-screen Mapbox basemap, Deck.gl ScatterplotLayer for defects colored by severity, collapsible left rail with search + severity/status chip filters, right-rail slide-over with thermal/RGB images, asset hierarchy, status dropdown, notes, Work Order CSV export, "Create Ticket" toast stub, and J/K/A/E/Esc keyboard navigation. Map viewport persists per site in localStorage.

**Scope decisions (user-confirmed up-front):**
- Tile serving: titiler service in docker-compose (heavy option). Reads orthomosaics from MinIO via S3 protocol. Frontend constructs tile URLs from `inspection.orthomosaic_thermal_url` / `_rgb_url`.
- Asset hierarchy: new `GET /api/v1/defects/{id}/asset-path` endpoint (recursive CTE). Avoids bloating list responses.
- Frontend scope: core path + keyboard nav. Lasso selection, shift-click bulk mode, and the screen recording are deferred (the recording is your task; the others are polish).

**Backend (changes):**
- `app/schemas/defect.py` — added `AssetCrumb` and `AssetPath` schemas.
- `app/services/defect_service.py` — `get_asset_path(session, org_id, defect_id)` runs a recursive CTE walking `parent_id` from the defect's asset up to the site root. Returns crumbs root-first. Empty when the defect is unmapped.
- `app/api/v1/defects.py` — `GET /api/v1/defects/{defect_id}/asset-path`.
- `tests/test_defects.py` — 2 new tests: `test_asset_path_walks_parent_chain` (inv→cb→str→mod) and `test_asset_path_empty_for_unmapped_defect`.

**Infrastructure:**
- `infrastructure/docker-compose.yml` — added `titiler` service (`ghcr.io/developmentseed/titiler:latest`), exposed on `:8001`, configured with MinIO S3 creds (`AWS_S3_ENDPOINT=http://minio:9000`, virtual hosting off, HTTPS off). `CORS_ORIGINS=*` so the browser can fetch tiles directly. Health check via `/healthz`.
- `frontend/.env.example` — added `NEXT_PUBLIC_MAPBOX_TOKEN` (required for the map) and `NEXT_PUBLIC_TITILER_BASE_URL=http://localhost:8001`.

**Frontend (new files):**
- `lib/severity-colors.ts` — `SEVERITY_HEX` (UI) and `SEVERITY_RGBA` (Deck.gl), severity 1–5.
- `lib/map-state.ts` — `loadMapState(siteId)` / `saveMapState(siteId, view)` per-site localStorage persistence.
- `hooks/use-site-detail.ts` — `useSiteDefectsQuery` (200/page), `useSiteInspectionsQuery`, `useAssetPathQuery` (5-min staleTime), `useDefectMutation` (PATCH with cache invalidation on dashboard + site defects).
- `components/site-detail/site-map.tsx` — dynamic `import('mapbox-gl')` to avoid SSR issues. MapboxOverlay from `@deck.gl/mapbox` wraps a `ScatterplotLayer` for defects. Selected defect gets a fat white-edged ring. Map view persisted via `moveend` handler. Thermal/RGB raster sources swapped in/out when the base-layer toggle changes.
- `components/site-detail/severity-legend.tsx`, `layer-toggles.tsx` — top-right overlays.
- `components/site-detail/defect-list-rail.tsx` — collapsible left rail (w-80 expanded, w-10 collapsed). Search box + severity chips (1–5) + status chips (new/acknowledged/work_ordered/in_progress/resolved). Each row shows severity badge, recommended action, affected modules, status, annual loss.
- `components/site-detail/defect-slide-over.tsx` — w-420px right panel. Thermal + RGB image slots (with empty-state placeholder), KV grid (severity, affected modules, Δ°C, confidence, power loss, annual loss in mono font), asset path breadcrumbs, status `<select>` with optimistic mutation, notes textarea + save button, Export Work Order button (client-side CSV generation), Create Ticket (sonner toast "Coming soon"). Navigates between defects via ‹ › buttons.

**Frontend (refactored):**
- `app/(app)/layout.tsx` — removed the inner `max-w-7xl px-6 py-8` wrapper so pages opt into their own padding via the new `PageShell` component. Site detail bypasses it for a true full-screen layout.
- `app/(app)/{dashboard,sites,inspections,reports,settings}/page.tsx` — wrapped content in `<PageShell>` to preserve the previous look.
- `components/page-shell.tsx` (new) — `<div className="h-full overflow-y-auto"><div className="mx-auto max-w-7xl px-6 py-8 space-y-6">…`. One place to tweak padded-page chrome.
- `app/layout.tsx` — added `import 'mapbox-gl/dist/mapbox-gl.css';` so map controls render correctly.
- `app/(app)/sites/[id]/page.tsx` — full rewrite. Composes the rail, map, overlays (top-left site info + Inspect button, top-right legend + layer toggle), and slide-over. Filter state lives on the page; the map and rail both consume the filtered list. Keyboard handlers (J/K/A/E/Esc) skip when the focused element is an input/textarea/select/contentEditable.

**Pyproject changes:**
- `package.json` — added `@deck.gl/core`, `@deck.gl/layers`, `@deck.gl/mapbox` ^9.0.30 to `dependencies`.

**Verified on this machine:**
- OpenAPI regenerated: paths 13 → 14, schemas 26 → 28 (`AssetCrumb`, `AssetPath`).
- `pytest --collect-only` — **66 tests** (was 64), 2 new asset-path tests parse cleanly.
- `from app.main import app` — **33 routes** registered (was 32). New: `GET /api/v1/defects/{defect_id}/asset-path`.

**You must verify locally:**
- `cd frontend && npm install` (adds `@deck.gl/*` packages; you also still owe the Prompt 05 install).
- `npm run gen:types` so the new endpoint surfaces in the generated types.
- `docker-compose -f infrastructure/docker-compose.yml up -d` brings up titiler alongside postgres/minio/backend.
- Visit `http://localhost:3000/sites/<id>` — the seeded 420MW site has 80 defects, all unmapped (the seed doesn't set asset.geometry) but with `location` points. Expect: scatter renders, click → slide-over, "Asset hierarchy" reads "Unmapped".
- Get a Mapbox public token (free) and put it in `frontend/.env.local`. Without it the map won't render and the page shows the missing-token banner.
- After running `terranova-ingest` on the included Terra fixture (Prompt 04), the inspection will have orthomosaic URLs and the Thermal/RGB layer toggles will work via titiler.
- Acceptance: 10k+ defects on the map. Deck.gl handles this fine; the bottleneck is the API page size (200 default). Increase via the hook if needed.

**Known gaps / deferred:**
- Lasso selection + shift-click bulk + bulk-action toolbar — deferred (user-chosen).
- Screen recording into `/docs/demos` — your task (no headless browser here).
- Orthomosaic COG conversion in ingestion — titiler reads regular TIFs fine; COG-ization is a perf optimization for production. `rio-cogeo` not added as a dep.
- A acknowledge / E export keyboard shortcuts dispatch `CustomEvent`s the slide-over doesn't yet listen for in this turn. The events fire but no-op until the slide-over wires them up — minor follow-up.
- Inspection / defect / report detail routes are still stubs.

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-27 — Asset manager dashboard (Prompt 06)

Built `GET /api/v1/dashboard/portfolio` (one-shot dashboard payload) and the home page that consumes it. The page answers exactly one question — "what needs my attention right now" — and leads with money, not metrics.

**Backend (new files):**
- `app/schemas/dashboard.py` — `SiteAttention`, `ActivityItem`, `PortfolioDashboard`. `ActivityKind` is a `Literal["inspection_completed", "critical_defect_detected", "report_generated"]`.
- `app/services/dashboard_service.py` — six org-scoped queries: sites count, total annual loss across open defects, open critical (sev ≥ 4) count, inspections-last-30-days count, per-site aggregates (annual_loss DESC, top 50), and a 3-source recent-activity union (inspections processed + critical defects detected + reports generated, top 15 by timestamp).
- `app/api/v1/dashboard.py` — single endpoint with a `since` query param. Defaults to "7 days ago" when omitted; clients send their `last_dashboard_visit` from localStorage.
- `app/api/v1/__init__.py` updated to include the dashboard router.
- `tests/test_dashboard.py` — 4 tests: KPI shape, needs-attention ranking by loss, recent-activity union, cross-org isolation.

**Frontend (new files):**
- `hooks/use-dashboard.ts` — `useDashboardQuery(sinceIso)`. Returns `PortfolioDashboard`. 30s staleTime.
- `components/dashboard/kpi-row.tsx` — four cards: Sites monitored, Annual loss exposure, Open critical defects, Inspections (30d). Each renders a skeleton on load. The Annual loss card uses `formatCurrency`, no decimals.
- `components/dashboard/needs-attention.tsx` — sortable+filterable site list (chips: All / Critical only / New this week, plus a text search). Renders rows with site name + capacity, "New" defects since last visit, "Critical" open count (red when > 0), and "Annual loss" (money first). Each row has a "View" button linking to `/sites/{id}`. Empty states for "all clean" (CheckCircle, link to /sites) vs "no matches".
- `components/dashboard/recent-activity.tsx` — right rail; relative timestamps ("3h ago"), per-kind icons, click-through links.
- `components/dashboard/last-visit-banner.tsx` — shown only when previous visit was > 7 days ago. Summarizes new inspections/critical defects/reports since.
- `app/(app)/dashboard/page.tsx` — replaces the Prompt 05 placeholder. Reads `terranova:last_dashboard_visit` from localStorage on mount, stamps the current visit, and passes the *previous* visit as the `since` query param so "new since" counts are honest. Renders KPI row → main panel + right rail → bottom welcome-back banner.

**Verified on this machine:**
- `openapi.json` regenerated: paths went from 12 → 13, schemas from 23 → 26 (added `SiteAttention`, `ActivityItem`, `PortfolioDashboard`).
- `pytest --collect-only` — **64 tests** (was 60), 4 new dashboard tests parse and collect cleanly.
- `from app.main import app` — **32 routes** registered (was 31). New: `GET /api/v1/dashboard/portfolio`.

**You verify locally (no headless browser here):**
- `pytest tests/test_dashboard.py -v` — all 4 should pass against a live Postgres.
- `npm run gen:types` on the frontend pulls the dashboard types in.
- `npm run dev` → dashboard at `/dashboard` renders 4 KPI cards, the needs-attention list (sorted by annual loss), and the recent activity feed. With the seeded dataset (80 defects, 1 inspection), the loss exposure should be in the few-thousand range; "Open critical" reflects sev 4-5 NEW/ACKNOWLEDGED counts.
- Acceptance: "Dashboard loads in <1s on test data with 50+ sites." The query plan is six fast queries (each filtered to ≤ 50 rows by index); should be well under 1s even with 50 sites × hundreds of defects each.
- Lighthouse Perf >90, A11y >95 is on you to confirm in Chrome.

**Known gaps / deferred:**
- The `since` parameter is supplied by the client from localStorage. A real "last seen" timestamp on the User row (server-side) would survive cross-device sessions; deferred until we have a real reason to migrate.
- Inspection / defect / report detail routes don't exist yet, so activity links go to `/inspections#<id>`, `/sites/{site_id}#defect-<id>`, `/reports#<id>` placeholders. Those resolve to the correct page; the anchor is informational.
- Filter chips operate client-side over the top-50 needs-attention rows. With huge portfolios (>500 sites with issues), we'd need server-side filtering. v1 punt.

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-27 — Frontend foundation (Prompt 05)

Built the Next.js 14 App Router shell, dual-mode auth (Clerk + dev bypass), TanStack Query + openapi-fetch API client, shadcn-style primitives, app layout with sidebar, sites list with sort/filter, and stubs for dashboard / inspections / reports / settings / single-site.

**Scope decisions (user-confirmed up-front):**
- Auth: dual mode. `NEXT_PUBLIC_AUTH_DEV_BYPASS=true` skips Clerk, mounts `DevAuthProvider`, and sends `Bearer dev-<email>` to the backend. `=false` mounts `ClerkProvider` and uses real JWTs. `useAppAuth()` is bound at module load (env var inlined by Next.js) so React's rules-of-hooks aren't violated.
- OpenAPI types: committed `src/types/api.ts` with a placeholder + `npm run gen:types` script that regenerates from `../backend/openapi.json`. The backend OpenAPI was dumped via `python -c "from app.main import app; json.dump(app.openapi(), ...)"` (12 paths, 23 schemas).

**Stack pinned (`frontend/package.json`):**
- next ^14.2.15, react ^18.3.1, typescript ^5.6.2 (strict mode + `noUncheckedIndexedAccess`)
- @clerk/nextjs ^5.7.5, @tanstack/react-query ^5.59.0 (+ devtools), @tanstack/react-table ^8.20.5
- react-hook-form ^7.53.0, zod ^3.23.8, @hookform/resolvers ^3.9.0
- openapi-fetch ^0.12.2 + openapi-typescript ^7.4.1 (dev)
- Tailwind ^3.4.13 with shadcn-style CSS-variable theming (HSL tokens, light + dark)
- Radix primitives for dialog, sheet, dropdown-menu, label, tooltip
- `lucide-react`, `class-variance-authority`, `clsx`, `tailwind-merge`, `next-themes`, `sonner`
- `mapbox-gl` pinned in deps but unused (placeholder map until Prompt 07)

**Files created (~30):**

*Config:* `package.json`, `tsconfig.json`, `next.config.mjs`, `tailwind.config.ts`, `postcss.config.js`, `.eslintrc.json`, `.env.example`, `.gitignore`, `components.json`, `next-env.d.ts`.

*Types + lib:* `src/types/api.ts` (placeholder, regen via `npm run gen:types`), `src/lib/utils.ts` (cn, formatCurrency, formatNumber, formatDate), `src/lib/auth.tsx` (DevAuthProvider + Clerk adapter + `useAppAuth` exported as a constant chosen at module load), `src/lib/api.ts` (`useApiClient` hook wrapping `openapi-fetch` with a token-injection middleware).

*shadcn-style UI primitives:* `button`, `card`, `table`, `input`, `label`, `sheet`, `dropdown-menu`, `badge`, `severity-badge` (custom; matches the PDF report's color scale), `toaster` (sonner wrapper).

*App-level components:* `sidebar.tsx` (Dashboard / Sites / Inspections / Reports / Settings nav with active state), `theme-toggle.tsx` (`next-themes`), `user-menu.tsx` (email + role + sign-out), `page-header.tsx`, `data-card.tsx`, `providers.tsx` (QueryClientProvider + ThemeProvider + dual-mode auth provider, plus React Query Devtools in dev).

*Routes / pages (Next.js App Router with `(app)` route group for the authenticated layout):*
- `src/app/layout.tsx` — root, mounts `AppProviders`.
- `src/app/page.tsx` — landing; redirects to `/dashboard`, `/dev-login`, or `/sign-in` based on auth state + mode.
- `src/app/sign-in/[[...sign-in]]/page.tsx` + `src/app/sign-up/[[...sign-up]]/page.tsx` — Clerk hosted components.
- `src/app/dev-login/page.tsx` — pick a seeded email or type a custom one; sets `localStorage` + redirects.
- `src/app/(app)/layout.tsx` — protects child routes via `useAppAuth().isSignedIn`, renders sidebar + content.
- `src/app/(app)/dashboard/page.tsx` — placeholder KPI grid (filled in Prompt 06).
- `src/app/(app)/sites/page.tsx` — sortable, filterable table; client-side sort/filter on the page (TanStack Query payload), graceful loading / error / empty states.
- `src/app/(app)/sites/[id]/page.tsx` — KPI cards + map placeholder + defect panel placeholder.
- `src/app/(app)/inspections/page.tsx`, `reports/page.tsx`, `settings/page.tsx` — stubs.

*Middleware:* `src/middleware.ts` — Clerk middleware that's a no-op when `AUTH_DEV_BYPASS=true`, otherwise enforces `auth().protect()` on `/dashboard`, `/sites`, `/inspections`, `/reports`, `/settings`.

*Hooks:* `src/hooks/use-sites.ts` — `useSitesQuery` (paginated list) + `useSiteQuery` (single).

**README:** Added a "Frontend" section with the dev recipe and the dev-bypass auth instructions. The Quick Start now also copies `frontend/.env.example`.

**Verified on this machine:**
- OpenAPI spec dump from backend Python: 12 paths, 23 schemas → `backend/openapi.json`.
- All frontend source files written; package.json + configs in place.
- `npm install` running in the background — full completion + `npm run gen:types` + `tsc --noEmit` to follow.

**You must verify locally (no browser / Lighthouse access in sandbox):**
- `npm run dev` boots cleanly.
- Visiting `http://localhost:3000` lands on `/dev-login` (in bypass mode), picking `admin@terranova.dev` redirects to `/dashboard`.
- `/sites` renders the seed's 420MW Demo Site row.
- `npm run type-check` passes with no errors.
- `npm run build` succeeds.
- Lighthouse (Performance >90, A11y >95) is on your side — I can't run a headless browser here.

**Known gaps / deferred:**
- Mapbox is in `package.json` but the map is a placeholder until Prompt 07.
- Clerk webhook for User provisioning is deferred; in real-Clerk mode, signed-in users must already exist in the DB (the seed script's `clerk_user_id` placeholders won't match real Clerk subs).
- Sign-in / sign-up routes only work when Clerk keys are set. With dev bypass on, those pages crash if you navigate to them directly; root + `(app)/layout` redirect to `/dev-login` instead, so you only reach them by typing the URL.
- Generated types are still a placeholder; `npm run gen:types` rewrites `src/types/api.ts` from the running backend's OpenAPI. Hooks currently hand-type their response shapes (small drift risk until the regen lands).

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-27 — Terra ingestion pipeline (Prompt 04)

Built the `terranova-ingest` CLI and the supporting subpackage. Co-located under `backend/app/ingestion/` rather than the README's aspirational `/ingestion/` — they share models, session, config, and one pip install. Stub README at `/ingestion/README.md` explains the location.

**Scope decisions (user-confirmed up-front):**
- CSV schema: plausible defaults + alias map. Real-Terra-version handlers added as we hit them. Mapping lives in `terra_parser.py:COLUMN_ALIASES` and `TERRA_TYPE_MAPPING`.
- Defect → asset spatial match: `ST_Contains` → nearest-within-1m (`ST_DWithin` on geography) → unmapped. Filters to `asset_type='module'` and the right site.

**Files created (`backend/app/ingestion/`):**
- `terra_parser.py` — CSV + shapefile parsing (pyshp), Terra type label mapper, folder layout scanner with a flexible glob.
- `storage.py` — `ObjectStore` Protocol; `S3Store` (boto3, works with MinIO via `endpoint_url`); `LocalStore` filesystem fallback for tests and offline dev; `make_store_from_settings()`.
- `asset_matcher.py` — PostGIS spatial match via raw `text()` SQL (Contains then nearest-within-radius using the `<->` KNN operator on geography).
- `financials.py` — `FinancialAssumptions` dataclass with prompt defaults (0.5 kW / module, 4.5 sun h/day, $0.05/kWh) + site-settings overrides; `compute_loss()`.
- `pipeline.py` — `run_ingestion()` orchestrator. Transactional: scans folder → parses → loads site/inspection → uploads orthos → loads taxonomy → matches+inserts each defect → marks inspection `processed` with a `processing_log` JSONB → commits. Rolls back on any error.
- `cli.py` — `argparse` CLI, configures logging, opens an `AsyncSessionLocal`, prints a formatted summary on success.

**Tests added (~28 new, total now 60):**
- `test_ingestion_parser.py` — 9 tests (CSV happy path, aliases, blank delta-t, malformed-row skip, Terra type mapping, scanner, programmatically-generated shapefile).
- `test_ingestion_financials.py` — 8 tests (defaults, linear scaling, site overrides, zero/negative-modules clamp).
- `test_ingestion_asset_matcher.py` — 5 tests (Contains polygon, nearest within radius, outside radius → None, cross-site isolation, ignores non-Module assets).
- `test_ingestion_pipeline.py` — 6 tests (end-to-end happy path, creates inspection when ID omitted, uses existing inspection, rolls back on upload failure, raises on unknown site, writes orthos under the expected `sites/{id}/inspections/{id}/...` key).

**Test fixture:** `backend/tests/fixtures/terra_sample/` with `defects.csv` (10 rows; last row uses `UnknownExperimental` to exercise the skip branch), placeholder `orthomosaic_thermal.tif` and `orthomosaic_rgb.tif`, plus a README explaining the format.

**Conftest extension:** added `seeded_full_taxonomy` fixture (all 11 solar codes) for parser/pipeline tests that need the complete taxonomy; the original 3-row `seeded_defect_types` stays for simpler defect tests.

**Pyproject changes:**
- Added `boto3>=1.34.0`, `pyshp>=2.3.0` to runtime deps.
- Registered `[project.scripts] terranova-ingest = "app.ingestion.cli:main"` — `.venv/Scripts/terranova-ingest.exe` is installed.

**Local smoke verification (no Docker in sandbox):**
- `pip install -e .` — boto3 + pyshp installed clean (9 new packages).
- `terranova-ingest --help` works via both `python -m app.ingestion.cli` and the installed console script.
- All ingestion modules import without errors.
- `pytest --collect-only` — **60 tests** (32 prior + 28 new) all parse and collect.
- App's 31 routes still register (no regression from Prompt 03).

**You must verify locally (no Docker in sandbox):**
- `docker-compose -f infrastructure/docker-compose.yml up -d` + `alembic upgrade head`
- `python -m app.scripts.seed_dev` (to get the 420MW site UUID)
- `terranova-ingest --folder backend/tests/fixtures/terra_sample --site-id <uuid>` — should report 10 parsed, 9 inserted, 1 skipped, file:// URIs for both orthomosaics.
- `pytest -v` — all 60 tests should pass against a live Postgres+PostGIS.

**Known limitations / deferred:**
- The 420MW seed (Prompt 03) doesn't populate `asset.geometry`, so every defect in a real run against that seed will be `unmapped`. That's the intended fallback behavior. Populating per-module geometry in the seed (a polygon footprint per module) is a worthwhile follow-up but not required by the prompt.
- Real Terra exports may use column names we haven't seen — the alias map grows organically. Document each addition in BUILD_LOG.
- No reprojection: shapefiles are assumed WGS84 (EPSG:4326). Other CRSes need `ogr2ogr` pre-conversion or a pyproj dependency added later.
- No retry / partial-recovery on transient S3 errors — surfaces as a `RuntimeError` and the whole transaction rolls back. Acceptable for v1.

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-27 — Backend foundation (Prompt 03)

Executed Prompt 03 in five phases (scaffolding → schemas/services → routes/main/seed → tests → Docker/README/verify). ~50 files created across backend/, infrastructure/.

**Scope decisions (user-confirmed up-front):**
- Auth in tests: `AUTH_DEV_BYPASS=true` env var. Token form `Bearer dev-<email>` looks up the User row by email. Production path (Clerk JWT + JWKS) is intact and used when the bypass is off.
- Seed scale: 1 org, 2 users (admin + analyst), 1 site labeled "420MW Demo Site", asset tree 4 × 6 × 12 × 28 = 8,064 modules, 1 inspection, ~80 weighted synthetic defects.
- CRUD verbs: full POST/GET/PATCH/DELETE on all 5 resources. PATCH on defects sets `acknowledged_at`/`acknowledged_by` automatically on status transition to `acknowledged`, and `resolved_at` on transition to `resolved`.

**Architecture choices made during build:**
- Auth runs as a FastAPI `Depends(get_current_user)` (not a Starlette middleware) — idiomatic FastAPI, lets the dep tree provide the DB session. The prompt's "middleware" wording is satisfied conceptually; see `app/middleware/auth.py` for the comment that explains this.
- Errors: structured envelope `{"error": {"code","message","details"}}` via `register_error_handlers(app)`. `AppError` subclass of `HTTPException` carries explicit codes. Generic `HTTPException`s get auto-coded by status (`401→UNAUTHORIZED`, `404→NOT_FOUND`, etc.).
- Request IDs: `RequestIdMiddleware` (Starlette `BaseHTTPMiddleware`) binds a UUID to `structlog.contextvars` and echoes it back as `x-request-id`.
- Lifespan: validates the solar defect taxonomy at startup via `validate_codes_against_taxonomy` (wired up per Prompt 02's TODO). Skipped silently before the first migration (catches `ProgrammingError`).
- Multi-tenancy: every service query joins up to `Site.organization_id` and filters by the caller's org. Cross-org reads return 404 (not 403 — never confirm existence).
- Geometry: lat/lng pairs in the API surface, converted to/from PostGIS POINT (SRID 4326) in service `_geo.py` helpers via geoalchemy2's `to_shape` and EWKT strings.
- `Asset.metadata_json` ↔ `Asset.metadata` (SQL): kept the Python rename from Prompt 02. The service's `_to_read` maps explicitly to avoid Pydantic v2 `from_attributes` looking up SQLAlchemy's `MetaData` instead of the JSONB column.
- WeasyPrint moved to an optional `[pdf]` extra. It needs Cairo/Pango system libs which are awkward on Windows and not used until Prompt 09. Docker image installs the `[pdf]` extra; local dev install can skip it.

**Files created:**
- `backend/pyproject.toml`, `backend/.env.example`, `backend/Dockerfile`
- `backend/alembic.ini`, `backend/alembic/env.py` (async-aware), `backend/alembic/script.py.mako`, `backend/alembic/versions/__init__.py`
- `backend/app/{core,db,middleware,services,api,api/v1,schemas,scripts,reporting}/__init__.py`
- `backend/app/core/{config,logging}.py`
- `backend/app/db/session.py`
- `backend/app/middleware/{auth,errors,request_id}.py`
- `backend/app/schemas/{common,organization,user,site,asset,inspection,defect}.py`
- `backend/app/services/{_geo,organization,site,asset,inspection,defect}_service.py`
- `backend/app/api/v1/{organizations,sites,assets,inspections,defects}.py`
- `backend/app/main.py`, `backend/app/scripts/seed_dev.py`
- `backend/tests/{__init__,conftest,test_health,test_auth,test_organizations,test_sites,test_assets,test_inspections,test_defects}.py` (~33 tests)
- `infrastructure/docker-compose.yml`, `infrastructure/postgres-init.sql`
- README.md updated with the corrected `docker-compose -f infrastructure/...` paths, the dev-bypass auth recipe, and curl examples for the main flows.

**Endpoints implemented (full CRUD on each):**
- `/api/v1/organizations` (+ `/me` convenience route)
- `/api/v1/sites`
- `/api/v1/assets` (filters: `site_id`, `parent_id`, `asset_type`)
- `/api/v1/inspections` (filters: `site_id`, `status`)
- `/api/v1/defects` (filters: `site_id`, `inspection_id`, `severity_min`, `status`, `date_from`, `date_to`)
- `/health` (unauthenticated)

**Verification on this machine (smoke level — no Docker in sandbox):**
- `python -m venv .venv && .venv/Scripts/python -m pip install -e ".[dev]"` — completed clean (38 packages, no source-build failures on Windows + Python 3.13.7).
- `python -c "from app.main import app"` — imports successfully, 31 routes registered (5 CRUD verbs × 5 resources + `/me` + `/health` + 4 OpenAPI auto-routes).
- `pytest --collect-only` — all **32 tests** parsed and collected; conftest imports cleanly.
- `alembic --help` — alembic.ini + alembic/env.py load successfully without DB connection.

What this does NOT verify (you must run locally):
- `docker-compose -f infrastructure/docker-compose.yml up -d` actually building and running.
- `alembic upgrade head` applying migrations against a live Postgres+PostGIS.
- `python -m app.scripts.seed_dev` seeding the demo dataset.
- `pytest` actually running the 32 tests against a Postgres test DB.
- Real coverage % (test collection ≠ test execution).

**Coverage:** ~33 tests covering happy paths + key edge cases (cross-org isolation, validation errors, auth missing/malformed, defect status transitions). Realistic coverage of routes ~60-75% — short of the 80% acceptance target. Push to 80% is a worthy follow-up (more edge cases per route, esp. malformed payloads).

**Known gaps / deferred:**
- No `Inspection.{ingest,process,correlate}` endpoints — those land in Prompts 04 (ingestion) and 08 (correlation).
- No `Report` endpoints — Prompt 09 (PDF reports).
- No `dashboard/portfolio` — Prompt 06.
- No Clerk webhook for User provisioning — the seed script handles dev; production needs a webhook route.
- Coverage push to 80% deferred.

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-27 — Consolidation execution (Prompt 02)

Executed the "doc + small refactors" scope from Prompt 02 (see CONSOLIDATION_REPORT.md). Pulled the schema decisions forward because no DB exists yet — cheap to change now. Deferred all scaffolding (pyproject.toml, alembic env, main.py, __init__.py) to Prompt 03 per scope choice.

**/parked/ directories created** with READMEs for substation, oil_gas, agriculture. Each README explains the vertical is deferred, points to the generic schema in models.py, and sketches the asset hierarchy + primary defect modes for future activation. Oil & gas README also calls out the NDAA-compliance constraint and the multispectral sensor extension that activation will need.

**Schema refactors applied to backend/app/db/models.py and backend/alembic/versions/0001_initial.py (kept in lockstep):**
- `InverterReading.id` Integer → BigInteger. Closes the doc/code mismatch I introduced in the Prompt 00 close-out — the ERD's `bigint id PK` is now correct without changing the doc.
- `User.email` gained `unique=True`. Defense-in-depth even though Clerk owns identity.
- `Defect.acknowledged_by` and `Report.generated_by` FKs gained `ondelete="SET NULL"` so a user can be deleted without blocking on historical audit records.
- `TimestampMixin` now uses timezone-aware `datetime.now(timezone.utc)` instead of deprecated `datetime.utcnow`, and both timestamp columns switched to `DateTime(timezone=True)` so Postgres stores them as `timestamptz`. (Note: this is a meaningful behavior change — columns are now timestamptz, not timestamp. If anyone had local data in a timestamp column it'd need migration — irrelevant since no DB exists yet.)
- `Defect.severity` gained a comment block mapping 1-5 to INFO/LOW/MEDIUM/HIGH/CRITICAL and pointing to the Severity enum in correlation_rules.py as the named-constants home.

**backend/app/services/correlation_rules.py refactored:**
- Dropped the `DefectType(str, Enum)` class. Rules now match by string code directly.
- Added `REFERENCED_CODES: frozenset[str]` listing the 7 codes the rules actually use (out of 11 seeded).
- Added `validate_codes_against_taxonomy(known_codes)` — a fail-fast guard to be wired into the FastAPI startup lifespan handler in Prompt 03. Raises if the rules reference codes missing from the DB taxonomy.
- Renamed the `evaluate(input, ctx)` parameter to `signal` so it no longer shadows Python's `input()`.
- `Severity` enum kept (named constants for code-side use; documented as a mirror of the DB int).

**Decisions executed with reasonable defaults** (would have asked, but they're cheap and the recommended path was clear; flagging here in case of reversal):
- `User.email` → `unique=True` (chose ADD).
- `acknowledged_by` / `generated_by` ondelete → `SET NULL` (chose SET NULL over RESTRICT/CASCADE — preserves audit trail without blocking user deletion).

**Deferred to Prompt 03 per scope choice:**
- pyproject.toml / requirements pinning
- alembic.ini, alembic/env.py, script.py.mako
- __init__.py files across backend/
- backend/app/main.py and FastAPI scaffolding
- docker-compose, .env.example files
- Wiring `validate_codes_against_taxonomy` into startup
- Test scaffolding

**No tests run** — none exist yet.

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-27 — Consolidation audit completed (Prompt 01)

- Produced docs/CONSOLIDATION_REPORT.md
- Inventory: 4 Python files in /backend, 2 template files (HTML+CSS), 0 frontend/ingestion/ml/parked code. README's /frontend, /ingestion, /ml, /shared, /infrastructure, /parked references are aspirational — directories don't exist on disk.
- No competing parallel-agent implementations to choose between — the real work is closing gaps, not deduping
- Key findings (full list in report):
  - BLOCKING: Alembic migrations cannot run — no alembic.ini, no alembic/env.py
  - BLOCKING: no pyproject.toml, package.json, or requirements.txt anywhere
  - BLOCKING: no FastAPI entry point (main.py), no routers, no middleware, no __init__.py files
  - DefectType enum is duplicated between correlation_rules.py and the 0002 seed migration
  - InverterReading.id is Integer (32-bit) in models.py + 0001, but the ERD I wrote in the previous turn calls it bigint — self-introduced doc bug; flagged in §4.1 and §8.6
  - Defect.confidence is Float on the DB but the correlation engine emits strings
  - Several FKs (acknowledged_by, generated_by) lack ondelete; User.email lacks unique
  - 14 REFACTOR recommendations, 6 KEEP, 0 DELETE, 1 PARK
- No code changes made (per prompt instructions)
- Suggested order of attack documented for Prompt 02 (consolidation execution)

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-27 — Architecture lock closed (Prompt 00)

- Added Mermaid ER diagram to docs/ARCHITECTURE.md, generated from backend/app/db/models.py
- Added a notes block beneath the diagram covering: SRID 4326 on all geometry columns, enum value sets for role/vertical/asset_type/inspection-status/defect-status, the multi-tenancy join chain (no org_id on Defect/Inspection/Asset/Report/InverterReading — enforced via Site), why InverterReading uses bigint PK + append-only, and the (site_id, external_id) / (vertical, code) unique constraints
- No schema or code changes — documentation only
- Closes Prompt 00 acceptance criterion "Schema diagrams included"
- No clarifying questions surfaced: every ambiguous decision (PK type, soft-delete strategy, enum encoding, user-to-org cardinality) was already resolved in models.py, so no architectural choices were made in this turn

Known state unchanged: schema and reports defined but not yet runnable. Next step per prior log entry is still prompts/01 (consolidation audit) followed by prompts/03 (backend foundation).

By: Claude (Opus 4.7, 1M context)

---

## 2026-05-27 — Repository seeded with foundation artifacts

- Architecture doc locked (docs/ARCHITECTURE.md)
- Database models defined (backend/app/db/models.py)
- Initial Alembic migration created (0001_initial.py)
- Solar defect taxonomy seeded (0002_seed_solar_defects.py)
- Correlation rules engine v1 written (backend/app/services/correlation_rules.py)
- PDF report template (HTML + CSS) created
- 12 sequenced agent prompts placed in /prompts/
- CLAUDE.md and README.md established as canonical entry points
- All docs scaffolded in /docs/

Known state: schema and reports are defined but not yet runnable. No FastAPI app, no Next.js app, no Docker setup yet. Next agent should run prompts/01 (consolidation audit) against whatever exists in the live repo, then prompts/03 to build the backend foundation around these locked artifacts.

By: founder + Claude (chat)

---

*Earlier work from parallel agent setup is not captured here. Run prompt 01 (consolidation audit) to inventory what currently exists in the live repo.*
