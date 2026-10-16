# Runbook — incident response

**Audience:** founder, at 3am, customer just emailed "the site is
down." Read top-to-bottom on first incident; jump straight to the
per-incident playbook on subsequent incidents.

**Drill cadence:** quarterly minimum (chaos-engineering style:
flip an env var to break something on staging, walk the runbook,
fix it, log lessons). Refresh after every real incident with
whatever was missing.

**Scope of this runbook**: outages + DB issues + auth issues +
single-customer issues. Six per-incident playbooks covering the
~80% of failures most likely to hit pre-pilot.

**Out of scope** (covered by other runbooks):

- **Disaster recovery / data loss** → see
  [`restore-from-backup.md`](restore-from-backup.md)
- **Secret leaks / credential rotation** → see
  [`secrets-rotation.md`](secrets-rotation.md)
- **Deploy failures** (build / dependency issues) → see
  [`render-deploy.md`](render-deploy.md) (the 7 deploy-blocker
  lessons section)
- **Security breach with confirmed exfiltration** → out of scope
  (separate `security-incident.md` runbook to be authored when
  this happens for the first time; same lessons-baked-in pattern
  as the others)

---

## The first 5 minutes (generic triage)

Whatever the incident is — customer email, Sentry page, monitoring
alert, gut feeling — start here. The goal of the first 5 minutes
is **figuring out what kind of incident this is** so you can
jump to the right playbook below.

### Minute 0-1 — confirm the report

If a customer emailed you: do you see the same symptom in your
own browser session?

1. Open `https://terranova-frontend.onrender.com` in an
   **incognito window** (rules out a stale cookie / cached
   session on your side)
2. Try to reach the page the customer described
3. If you can reproduce → it's probably a real incident; continue
4. If you CANNOT reproduce → it might be customer-specific
   (auth state, browser quirk, region); see the "customer can't
   sign in" or "customer reports wrong data" playbooks

### Minute 1-3 — check the four monitoring surfaces

In four browser tabs (open all of these immediately; don't
sequentialize, you want context before acting):

1. **Render dashboard** — `terranova-backend` Events tab + Logs
   tab. Latest event status + latest log lines.
2. **Sentry** — `terranova-drones-llc` org → `python-fastapi`
   project (for backend errors) + `javascript-nextjs` project
   (for frontend errors). New unresolved issues in the last
   hour.
3. **GitHub Actions** — recent workflow runs. Anything red?
4. **Backend `/health`** — quick check from a new terminal:
   ```powershell
   curl.exe -s -w "`nHTTP_STATUS=%{http_code}`n" https://terranova-backend-bbqs.onrender.com/health
   ```

### Minute 3-5 — classify

Based on what the four surfaces show, pick a row:

| Symptom | Likely playbook |
|---|---|
| `/health` returns 5xx OR HTTP_STATUS=000, AND Render Events shows "Failed Service" or recent crash | **Backend down** |
| `/health` returns 503 with `reason: db` AND Render PG dashboard shows issues | **DB unreachable** |
| Backend healthy BUT report PDFs won't render / image uploads fail | **S3 storage down** |
| Customer reports "can't sign in" AND `/health` is fine AND other users can sign in | **Customer can't sign in** |
| ALL users can't sign in AND `/health` is fine AND Sentry shows Clerk API errors | **Clerk auth down** |
| Customer reports specific data being wrong / missing (a defect not showing, a report missing a field) | **Customer reports wrong data** |
| None of the above fit cleanly | Use the generic-process section at the bottom |

---

## Severity rubric

Pick the severity before doing anything else (drives response
intensity + comms cadence):

| Severity | Definition | Examples | Response cadence |
|---|---|---|---|
| **SEV-1** | Prod fully down OR data loss / corruption confirmed | Backend hard-down for all users; DB returning corrupted reads; auth completely broken | Drop everything; comms to customers within 30 min; status update every 30 min until resolved |
| **SEV-2** | Prod degraded; some features broken; workarounds exist | Reports won't render (PDF generation broken) but UI works; specific endpoint 500ing; one customer affected | Address same-day; comms within 2h IF customer-impacting |
| **SEV-3** | Non-critical; cosmetic; single-user; recoverable workaround | UI typo; single user's edge-case data display; performance regression on rarely-used endpoint | Address within a week; no comms unless customer surfaces it |

When in doubt, **escalate up** — call it SEV-1 if you're not sure
between SEV-1 and SEV-2. Easier to de-escalate than to retroactively
explain why you didn't take an outage seriously.

---

## Playbook A — Backend down

**Symptom**: `/health` returns 5xx or HTTP_STATUS=000; Render
Events shows "Deploy failed" or "Failed Service" recently;
customers can't load the site (frontend shows network errors).

**Default severity**: SEV-1 (full outage).

### Detect

- Sentry triggers an alert (the `python-fastapi` project gets a
  burst of new issues if requests start 500ing)
- Customer email: "site is down"
- Your own `/health` curl returns non-200

### Triage (first questions)

1. **Did a deploy just happen?** Render → `terranova-backend` →
   Events tab. If a deploy was attempted in the last 15 min and
   it shows "Failed", the cause is almost certainly that deploy.
   The fix: **rollback** (see Mitigate step 1 below) — don't
   debug the failed deploy in production.
2. **Did anything change OUT-OF-BAND?** Check:
   - Did you (or anyone) rotate a credential in the last hour?
     → see [`secrets-rotation.md`](secrets-rotation.md) step 1d: both
     services carry a MANUAL `DATABASE_URL` (`sync: false`) that a
     rotation does not update
   - Did anyone touch Render env vars manually?
   - Did Render itself have a status incident? Check
     `https://status.render.com` in another tab.
3. **What's in the Logs tab?** Top of the Logs tab will usually
   tell you which kind of failure: import error, asyncpg
   connection error, missing env var, etc. Read the most recent
   ~30 lines.

### Mitigate

Pick the first row that matches:

| If you find | Do this |
|---|---|
| Recent deploy is the cause + previous deploy was healthy | Render → `terranova-backend` → Events tab → find the last "Deploy live" event → click "Rollback to this deploy" |
| asyncpg `InvalidPasswordError` in logs + recent secret rotation | Follow [`secrets-rotation.md`](secrets-rotation.md) step 1d (manual `DATABASE_URL` paste on BOTH the backend and the report worker — they are `sync: false`; nothing propagates) |
| Render itself is down per status.render.com | Wait + monitor (you can't fix Render). Comms to customers ("our hosting provider is having an incident"). |
| Logs show out-of-memory / OOM kill | Render → service → Settings → Resources → bump instance size temporarily. Investigate the memory leak after recovery. |
| Logs are silent / empty / show only health checks | Trigger a manual restart: Render → Manual Deploy → Restart. Sometimes the container is just wedged. |
| Cause is unclear after 10 min of investigation | Roll back to the last known-good deploy anyway (Render → previous "Deploy live" → Rollback). Investigation can continue with prod restored. |

### Verify

After applying the fix:

1. Wait for Render to show "Deploy live" / "Live" status
2. `curl /health` from your terminal — must return
   `{"status":"ok"}` + HTTP_STATUS=200
3. Open the frontend in an incognito window — must load the
   `/dashboard` page (or sign-in flow) without errors
4. Hit one read endpoint to confirm DB connectivity:
   ```powershell
   curl.exe -s https://terranova-backend-bbqs.onrender.com/api/v1/sites
   ```
   (Will return 401 without auth — that's fine; 401 proves the
   backend is alive + Clerk validation is wired. A 5xx here
   means the fix didn't take.)

### Record

After resolution:

1. Note the start + end time of the incident (Sentry's first
   issue timestamp + the recovery time from /health)
2. Add a row to the Drill log at the bottom of this runbook
3. If this incident revealed a gap in the runbook itself, edit
   the runbook + commit (concurrent-with-execution pattern)

---

## Playbook B — DB unreachable

**Symptom**: `/health` returns 503 with body
`{"status":"unhealthy","reason":"db"}`; Sentry shows
`asyncpg.exceptions.*` errors; reports / dashboards return errors.

**Default severity**: SEV-1 (read endpoints all break when DB is
unreachable).

### Detect

- Sentry burst of `asyncpg.exceptions.ConnectionDoesNotExistError`,
  `OperationalError`, or `InvalidPasswordError`
- `/health` 503 with `reason: db`
- Render PG dashboard shows the service as "Suspended" or
  "Restoring"

### Triage

1. **Is Render PG itself down?** Render → `terranova-postgres` →
   Events tab. Look for "Suspended" / "Restarting" events.
2. **Is the password wrong?** Look at the `asyncpg` error in
   logs: `InvalidPasswordError` = credential mismatch; that
   matches the "did anyone rotate?" question.
3. **Is the connection pool exhausted?** If you see
   `TooManyConnectionsError` or "remaining connection slots", the
   backend is opening too many connections. Restart the backend
   to release them.

### Mitigate

| If you find | Do this |
|---|---|
| Render PG showing "Suspended" | Render → `terranova-postgres` → Resume. Wait until "Available". |
| `InvalidPasswordError` after a recent rotation | [`secrets-rotation.md`](secrets-rotation.md) step 1d — check the report worker too |
| `TooManyConnectionsError` | Restart backend (Manual Deploy → Restart). Investigate connection-leak source after recovery (check for missing `async with` on session contexts) |
| Render PG is healthy, password is right, but backend STILL can't connect | Check the DB's `ipAllowList` in `render.yaml` (declared `0.0.0.0/0` since #872) and the Postgres Info page → Networking → "PostgreSQL Inbound IP Rules". Render-internal services are always allowed; external consumers (backup, `psql`) are not when the list is EMPTY — an empty list means block all, and a dashboard edit is reverted by the next blueprint sync, so fix it in `render.yaml`. |
| DB is genuinely broken (data corruption, schema mismatch) | Escalate to disaster recovery — see [`restore-from-backup.md`](restore-from-backup.md). |

### Verify

1. `/health` returns 200 with `{"status":"ok"}`
2. A read endpoint returns its expected shape (sites / reports /
   anything that hits the DB) — 401 if unauth'd is fine
3. Sentry stops accumulating new asyncpg errors

### Record

Same as Playbook A's Record step.

---

## Playbook C — S3 storage down

**Symptom**: report PDFs won't render; image uploads fail;
backend logs show `botocore.exceptions.EndpointConnectionError`
or 5xx from S3 API; users see "report unavailable" or upload
spinner that never completes.

**Default severity**: SEV-2 (UI mostly works; reports + uploads
are broken — significant degradation but not full outage).

### Detect

- Sentry: `botocore.exceptions.*` errors clustered around an S3
  operation
- Customer report: "can't see my report" / "upload failed"
- Manual: open a known report; if iframe shows "report
  unavailable" + Sentry has the corresponding error, you've got
  S3 issues

### Triage

1. **Is AWS S3 actually down?** Check
   `https://status.aws.amazon.com/` for the region you're in
   (we're in us-west-2 per the C9 hosting target memo — match
   the region).
2. **Did the S3 credential change?** AWS access keys can be
   rotated independently of the PG password. Check Sentry for
   `403 Forbidden` vs `5xx` — 403 = auth issue; 5xx = AWS-side
   issue.
3. **Is the bucket reachable from your network?** Test:
   ```powershell
   aws s3 ls s3://<BUCKET_NAME>/ --max-items 1
   ```

### Mitigate

| If you find | Do this |
|---|---|
| AWS region-wide S3 incident | Wait + monitor. Comms to customers ("AWS S3 is experiencing an incident; reports + uploads are temporarily unavailable; we'll update when AWS reports recovery"). |
| AWS credential rejected (403) | Rotate the S3 credentials via AWS IAM. Update Render env vars `S3_ACCESS_KEY` + `S3_SECRET_KEY` (sensitive — paste from password manager). Restart backend. |
| Bucket policy broken | AWS console → S3 → bucket → Permissions → Bucket Policy. Compare against the policy committed at `terranova/backend/infra/s3-bucket-policy.json` (if it exists) or restore from a known-good snapshot. |
| Single specific operation failing (one report won't render but others do) | This is probably NOT S3 — it's a per-record data issue. Switch to Playbook F (customer reports wrong data). |

### Verify

1. Re-generate a report (frontend → `/reports/[id]` → Regenerate
   button if available, OR backend admin script `python -m
   tnv.report regenerate <inspection-id>`)
2. Upload a test image (frontend → site map → drop a photo on a
   defect)
3. Both must succeed

### Record

Same as Playbook A's Record step.

---

## Playbook D — Clerk auth down (all users)

**Symptom**: NO users can sign in; sign-in page loads but
authentication fails; Sentry frontend project shows Clerk SDK
errors; backend `/api/v1/*` all return 401.

**Default severity**: SEV-1 (no users = full outage).

### Detect

- Sentry frontend: `ClerkAPIError` cluster
- Customer report: "I can't sign in" (multiple users)
- Manual test in incognito: sign-in page loads, but submitting
  credentials returns an error

### Triage

1. **Is Clerk itself down?** Check
   `https://status.clerk.com/` in a browser tab. They usually
   post within minutes of any incident.
2. **Did the Clerk env vars change recently?** Render →
   `terranova-backend` Environment tab + `terranova-frontend`
   Environment tab. Look for any recently-edited Clerk-related
   env var (CLERK_ISSUER / CLERK_JWKS_URL / CLERK_AUDIENCE /
   CLERK_SECRET_KEY / NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY /
   CLERK_WEBHOOK_SIGNING_SECRET).
3. **Did your Clerk application get suspended?** Check Clerk
   dashboard for warnings (billing issues, ToS violations,
   etc.).

### Mitigate

| If you find | Do this |
|---|---|
| Clerk status page reports an incident | Wait + monitor. Comms to customers ("our authentication provider is having an incident; you may not be able to sign in"). |
| A Clerk env var was edited recently + auth was working before | Revert the change (Render → service → Environment → find the recently-edited var → reset to the value that was there before). Frontend rebuilds; backend restarts. |
| Clerk webhook signing secret got rotated | Update `CLERK_WEBHOOK_SIGNING_SECRET` on the backend. Without it, user provisioning silently fails (new sign-ups don't get backend rows). |
| Clerk JWT template changed (audience / issuer / format) | Match the backend env vars to the new template. Per deploy-day landmine: `CLERK_AUDIENCE` must be UNSET when Clerk's JWT template has no `aud` claim. |
| Clerk app suspended | Resolve in the Clerk dashboard (billing / support). Nothing you can do platform-side. |

### Verify

1. Sign in via the live site (incognito; with your real account
   or a test account)
2. After sign-in, hit a backend endpoint that requires auth
   (frontend `/dashboard` should load real data)
3. Sentry stops accumulating new Clerk errors

### Record

Same as Playbook A's Record step.

---

## Playbook E — Single customer can't sign in

**Symptom**: ONE customer reports they can't sign in. Other
users CAN sign in. `/health` is fine. No Sentry burst.

**Default severity**: SEV-3 by default; escalate to SEV-2 if
the customer is mid-onboarding or has a deadline.

### Triage

1. **Have they done this before?** Sign-in working previously +
   broken now = probably an account state issue. Sign-in NEVER
   working = probably a provisioning issue from the Clerk
   webhook race condition (per deploy-day landmine: `user.created`
   webhook can arrive before `organization.created`, leaving the
   user with no org).
2. **What's the exact error they see?** Ask for a screenshot of
   the sign-in error message. Generic "Invalid email or password"
   ≠ specific "User not provisioned".
3. **What does the audit log show?** Query for sign-in attempts
   from that user:
   ```powershell
   gh api repos/badwookie208/TerranovaDrones-Inspection-Platform-/dispatches `
     -F event_type=audit-log-query `
     -f client_payload[user_email]=<email>
   ```
   (Or use the customer-frontend `/audit` page if you're signed
   in as an admin.)

### Mitigate

| If you find | Do this |
|---|---|
| User says "Invalid email or password" + they're sure of credentials | Have them use Clerk's "Forgot password" flow. If that doesn't arrive in their inbox, check Clerk dashboard for the user's email + bounce status. |
| User says "Not authorized" or "User not provisioned" + they can sign in via Clerk but backend rejects | The Clerk webhook didn't fire (or arrived in wrong order). Provision them manually: backend Shell → `python -m terranova.backend.scripts.provision_user --email <email>` (or the equivalent admin script). |
| User says page loads but submitting credentials does nothing | Browser issue likely. Have them try a different browser / incognito / clear cookies for `terranova-frontend.onrender.com`. |
| User says they're getting MFA codes but the codes don't work | Clock skew on their device. Have them check the device's clock is set correctly + sync to NTP. |

### Verify

1. The customer reports successful sign-in
2. They can see their expected data after sign-in (the rows are
   org-scoped per multi-tenant rules; if they see another org's
   data, that's a P0 incident — escalate to SEV-1)

### Record

If the customer's report revealed a new sign-in failure mode,
add a row to this playbook's "If you find" table.

---

## Playbook F — Customer reports wrong data

**Symptom**: Customer email "the report is showing X but it
should show Y" / "this defect's severity is wrong" / "my site's
KPI is wrong on the dashboard".

**Default severity**: SEV-2 (data trust issue; one customer
affected; address same-day).

### Triage

1. **What's the specific data point?** Ask for: site short_id +
   inspection date + the field they think is wrong + what value
   they expect.
2. **Reproduce it yourself** with admin auth in incognito.
3. **Compare against the source**:
   - Operator-side `analysis/anomalies.json` for the inspection
     (the ground truth)
   - Backend DB query for the corresponding row
   - Frontend display

The bug is almost always at one of three layers:

| Layer | Symptom | Fix path |
|---|---|---|
| Operator-side analysis | `anomalies.json` itself has the wrong value | Re-run the analysis with fixed inputs; re-publish to the SaaS backend |
| Backend ingestion | `anomalies.json` is correct but the DB row is wrong | Re-ingest the inspection (`python -m tnv.publish <site_dir>` or equivalent); check for transformation bugs |
| Frontend display | DB row is correct but the frontend renders the wrong thing | UI bug; needs a code fix + redeploy |

### Mitigate

Depending on which layer:

- **Operator-side**: re-run analysis on the operator's machine,
  re-publish. Customer-visible data updates within minutes.
- **Backend**: re-ingest. If the bug is a one-time transformation
  error, fix the row directly via SQL (with a written justification
  in the audit log). If it's systematic, file an incident +
  schedule a fix.
- **Frontend**: file an issue; ship a fix PR; deploy. If it's
  blocking the customer, prioritize.

### Verify

1. Customer confirms the data now looks right (in their own
   session, not yours — they may have a cached page)
2. Adjacent records check OK (if you fixed one row by hand, did
   you create drift between related rows?)

### Record

If this was a data-integrity bug class that could affect other
customers, add it to the post-incident retrospective + schedule
a sweep of affected records.

---

## Customer communication

If incident is **SEV-1** OR **SEV-2 AND customer-impacting**,
send a comms email within the cadence above.

### SEV-1 first-contact template

Send within 30 min of confirming the incident. Don't wait until
you've fixed it — customers need to know you're aware.

Subject: `Terranova service issue — investigating`

```
Hi <customer name>,

We're aware that <symptom: "the site is currently unreachable" /
"reports are not generating" / "sign-in is failing"> and are
actively investigating.

What we know so far:
- Started: <ISO timestamp>
- Affected: <"all customers" / "your specific account" / "report
  generation only">
- Cause: <"under investigation" / "AWS S3 region incident" /
  "we believe this is related to a recent deploy and are
  rolling back">

We'll send an update within 30 minutes regardless of whether
we have a resolution.

If this is blocking time-sensitive work, reply to this email
and we'll prioritize.

— <your name>
Terranova
```

### SEV-1 30-minute updates (until resolved)

Same subject + `[UPDATE <N>]` prefix:

```
[UPDATE 1] Terranova service issue — investigating

Status: <"actively working" / "fix in progress" / "monitoring
recovery">.

What's happened since the last update:
- <one or two bullets>

Next update: <ISO timestamp; same 30-min cadence>.

— <your name>
```

### SEV-1 resolution

```
[RESOLVED] Terranova service issue

The issue is resolved as of <ISO timestamp>. Service is fully
operational.

Summary:
- Duration: <hh:mm> from <start> to <end>
- Cause: <one-sentence root cause>
- Impact: <"all customers" / "<specific subset>">
- Fix: <one-sentence what you did>

We'll send a post-incident summary with more detail within 48
hours. If you noticed any data anomalies that persist after
resolution, please reply and we'll investigate.

— <your name>
```

### SEV-2 customer-impacting template

Send within 2 hours. Shorter than SEV-1 (no 30-min update cadence):

```
Subject: Terranova — partial service issue

Hi <customer name>,

<Specific feature> is currently <symptom>. The rest of the
platform is working normally. We're working on the fix; ETA
<best guess; "within the hour" / "by end of day">.

Workaround in the meantime: <"use the export-to-CSV instead of
the PDF report" / "no workaround currently — please wait">.

— <your name>
```

### Comms anti-patterns (don't do these)

- **Don't make assurances you can't keep.** "We'll have this
  fixed in 15 minutes" → if it takes 2 hours, you've broken
  trust beyond the original incident.
- **Don't blame vendors by name in first-contact emails.** "It's
  Render's fault" reads as evasion even when true. Save vendor
  attribution for the resolution email.
- **Don't apologize repeatedly.** One genuine "we're sorry" in
  the resolution email beats five "sorry sorry sorry" in
  update emails.
- **Don't go silent.** Even "no update; still investigating" is
  better than a 2-hour gap when customers are watching.

---

## Post-incident retrospective

Within 48 hours of any SEV-1 OR repeat SEV-2:

### Retrospective template

Commit at `docs/incidents/<YYYY-MM-DD>-<short-slug>.md`:

```markdown
# Incident: <short slug>

**Date:** <ISO>
**Severity:** SEV-<N>
**Duration:** <hh:mm>
**Customer impact:** <"all customers" / "<specific subset>">

## Timeline (UTC)
- HH:MM — first signal (Sentry alert / customer email / monitoring)
- HH:MM — confirmed the incident + classified as SEV-<N>
- HH:MM — comms email sent to affected customers
- HH:MM — root cause identified
- HH:MM — fix applied
- HH:MM — /health green + customers can reach the platform
- HH:MM — resolution comms sent

## Root cause
<one-paragraph technical explanation; what specifically broke
and why>

## What went well
- <2-3 bullets; things that helped you respond quickly>

## What went badly
- <2-3 bullets; things that slowed you down OR that you'd
  change in hindsight; this is the most important section>

## Action items
- [ ] <fix to prevent this from happening again — code change,
  config change, monitoring addition, etc.>
- [ ] <runbook update if the runbook didn't fit the incident>
- [ ] <docs / process change>

Each action item gets an owner + due date. Track in a separate
issue / PR.
```

### Action-item discipline

The most common post-incident failure is **not following through
on action items**. Two-week rule: every action item from the
retrospective should have a PR open within 2 weeks. If you can't
get to it, write a one-line justification in the retrospective
explaining why it's deprioritized (and accept that the same
incident may recur).

---

## Generic process (for incidents that don't fit a playbook)

If your incident doesn't match any of Playbooks A-F above:

1. **Document as you go.** Open a scratch text file + append a
   line every time you do anything (timestamp + action). This
   becomes the timeline in the retrospective.
2. **Classify severity** using the rubric above. Default to
   SEV-1 if you're not sure.
3. **Comms early.** Send the SEV-1 first-contact email even if
   you don't know what's wrong yet. "Investigating, will update
   in 30 min" is enough.
4. **Make changes one at a time.** Multi-change debugging is
   how you turn a SEV-2 into a SEV-1. Apply one hypothesis →
   verify outcome → next hypothesis.
5. **If you're stuck for 30+ minutes**, escalate by:
   - Asking the platform AI for help (you're reading this with
     `claude code`; just describe the symptoms)
   - Searching for the error message on GitHub (any other
     project hit the same?)
   - Filing a ticket with the affected vendor (Render / Clerk /
     AWS)
6. **Roll back early.** If you suspect a recent deploy is the
   cause + a rollback is available, do it. Investigation can
   continue with production restored.

---

## Drill log

Past incidents — append after each real incident or quarterly
drill. Keeps the playbooks honest (an empty drill log = no
real-world validation).

| Date (UTC) | Sev | Playbook | Duration | Notes |
|---|---|---|---|---|
| _(no real incidents yet; first row will be filled when the first one happens)_ | | | | |

---

## When to update this runbook

- **After every real incident** (concurrent-with-execution
  pattern from secrets-rotation.md). If a playbook didn't fit
  cleanly, edit it. If the incident revealed a new failure mode
  not covered, add a playbook.
- **Quarterly drill cycle**. Pick one playbook + walk it on
  staging (or a deliberate prod break in a quiet window).
  Update timing estimates + step-by-step steps based on
  reality.
- **When platform surface area expands.** New external dependency
  (Stripe, Resend, etc.) → new playbook section. New service
  type → new symptom row in the triage table.
