# Presigned object URLs — stop serving customer deliverables from a public bucket

**Status:** **PR-1 BUILT 2026-08-18.** The backend now mints presigned GETs; see
"What PR-1 shipped" below. PR-2 (frontend) turned out to need NO code — and PR-3
(scope the bucket) was already true before this arc opened. One owner
observation is still owed (below).

⚠️ **READ THE SEVERITY INVERSION BELOW BEFORE QUOTING THIS ARC.** This is not
"close a leak" — the leak branch was CLOSED on 2026-08-12. It is "make customer
files reachable at all".
**Date:** 2026-08-12
**Domain:** `terranova/backend/app/ingestion/storage.py`, the API serialisers that
emit `*_url` fields, `terranova/frontend/src/lib/storage-url.ts` + 9 call sites,
and the prod S3 bucket policy.
**Origin:** the 2026-08-11 eight-agent web-app audit's single still-open finding.

## The problem, verified 2026-08-12

Two facts, each checked directly rather than inherited from the audit:

1. **Nothing signs anything.** `grep -rn "presign\|generate_presigned\|signed_url\|
   X-Amz-Signature" terranova/backend` → **zero matches**.
   `toPublicUrl` (`storage-url.ts:13`) is `${base}/${path}` and nothing else.
2. **Customer data flows through it.** Nine call sites pass customer objects to
   `toPublicUrl`: `reports/[id]`, `report-preview-modal`, `inspection-reports-card`
   (report PDFs) · `defects/[id]`, `field-bottom-sheet` (defect photos) ·
   `inspections/[id]` (both orthomosaics) · `documents/page` (the hub) ·
   `settings/page` (the org logo — the *only* benign one).

Object keys are deterministic, from code:

| prefix | source | public? |
|---|---|---|
| `orgs/{org_id}/logo{suffix}` | `api/v1/organizations.py:118` | **yes, by design** |
| `sites/{id}/inspections/{id}/reports/{report_id}.pdf` | `services/report_service.py:33` | no |
| `sites/{id}/inspections/{id}/defects/...` | `services/defect_service.py:949` | no |
| `sites/{id}/inspections/{id}/orthomosaic_{thermal,rgb}.tif` | `ingestion/pipeline.py:132,137` | no |

⇒ **Exactly one of these is true, and they are mutually exclusive:**

* **(a)** the bucket grants anonymous `GetObject` broadly ⇒ every deliverable is
  anonymously fetchable, unrevocably, by anyone holding a URL. One forwarded
  report link yields the site + inspection UUIDs; strip the tail for the
  full-resolution thermal orthomosaic. For a substation site that is CEII/BCSI.
* **(b)** the bucket is scoped to `orgs/*` (as `reference-terranova-platform`
  records was applied 2026-07-11) ⇒ report preview, defect photos, ortho
  downloads and the documents hub are **broken in production right now**.

🔑 **Settle it before building**: open a report PDF in the app while signed in.
Renders ⇒ world (a). ⛔ Do NOT probe a made-up key to decide this — without
`s3:ListBucket`, S3 returns 403 for a missing object whether or not the prefix is
public, so a fabricated path returns the same 403 in both worlds and reads like a
pass. (Tried 2026-08-12; the control probe on the known-public `orgs/*` prefix
came back 403 too, which is what exposed the method as non-discriminating.)

## ✅ SETTLED 2026-08-12 — IT IS WORLD (b). THE BUCKET IS NOT PUBLIC.

The owner supplied a **real** report key from the running app. Fetched from a
machine with no AWS credentials, no Clerk session and no cookies:

| target | result |
|---|---|
| the report PDF, exactly as given (HEAD) | **403** |
| same key, ranged GET | **403** (`WebException`, AWS `Server: AmazonS3`) |
| `…/orthomosaic_thermal.tif` (tail stripped) | **403** |
| `…/orthomosaic_rgb.tif` (tail stripped) | **403** |

⇒ **The catastrophic-exposure branch is CLOSED.** Customer deliverables are not
anonymously readable, the deterministic-key escalation does not work, and the
live bucket matches the `orgs/*`-scoped policy `reference-terranova-platform`
records as applied 2026-07-11 — not the whole-bucket grant the deploy runbook
instructed until it was corrected today.

🔴 **But that makes the OTHER branch the live one, and it is a real defect:**
**S3 cannot authenticate a browser session.** There is no Clerk-aware layer in
front of it, so a raw `s3.us-east-2.amazonaws.com` URL that is 403 anonymously
is 403 for a signed-in customer too. Everything routed through `toPublicUrl` —
report PDFs, defect photos, orthomosaic downloads, the documents hub — cannot
load in production. The org logo works because `orgs/*` is genuinely public,
which is exactly why the logo was the thing verified in July.

⏭️ **One observation still owed, and it is one look:** does a report PDF actually
render in the app? If it does, some path other than `toPublicUrl` is serving it
and that path must be found before this arc is scoped further. If it does not,
the arc below is the fix and its priority is customer-facing breakage rather
than exposure.

⚠️ The severity of this arc therefore INVERTS: it is no longer "close a leak"
but "make customer files reachable at all, without opening one". The design is
unchanged — short-lived presigned GETs minted behind the existing org-scoping
check — but PR-3 (scope the bucket) is already true, so it becomes a
verification step rather than a change.

## Why this is one change and not two

Scoping the bucket without presigning breaks the product; presigning without
scoping the bucket closes nothing, because the old public URLs keep working.
They ship together, in this order, or the deployment has an outage or a hole.

## Proposed shape

1. **PR-1 — backend mints presigned GETs.** `S3Store` grows a
   `presigned_url(key, expires_in)`; the serialisers that today emit a raw
   `s3://` URI emit a signed HTTPS URL instead. Expiry short (minutes), because
   the whole point is revocability. `LocalStore` keeps returning `file://` so dev
   is unchanged.
   ⚠️ **The authorisation decision moves to mint time.** Today the object URL is
   handed out by an endpoint that already checked org scoping; that check must be
   the thing gating the signature, or a signed URL becomes a capability leak of
   its own.
2. **PR-2 — frontend stops constructing URLs.** `toPublicUrl` keeps handling
   `http(s)` passthrough (which is what a presigned URL is) and the `orgs/*`
   logo case; the 8 customer-data call sites consume the server-supplied URL
   directly. ⚠️ A presigned URL **expires**, so anything cached in TanStack
   Query or rendered into a long-lived `<img>`/`<iframe>` needs a refetch path —
   the failure mode is a broken image an hour into a session.
3. **PR-3 — scope the bucket** to `orgs/*` per the corrected runbook, and verify
   with a real key that a `sites/` object returns 403 anonymously.

## What this does NOT fix

* **Already-leaked URLs.** If the answer is (a), every URL ever forwarded stays
  valid until the bucket is scoped — and there is no log of who fetched what,
  because S3 access logging is not enabled either. Scoping is the revocation.
* **The audit-log gap.** CIP-011 asks who READ BCSI material; the audit log
  records writes only (`ACTIONS = ['','create','update','delete']`). A presigned
  mint is a natural place to record a read, but that is a separate finding —
  see [[project-web-app-audit]].

## Related

- `docs/operator/runbooks/render-deploy.md` §1d — corrected 2026-08-12; it had
  instructed the whole-bucket public read that produces world (a).
- `reference-terranova-platform` — records the `orgs/*`-scoped policy applied and
  logo-verified 2026-07-11, which is the evidence for world (b).


## ✅ What PR-1 shipped (2026-08-18)

`app/core/object_urls.py` — `sign_object_uri()` plus two Pydantic annotated
types, and `S3Store.presigned_url()` / `LocalStore.presigned_url()`.

**Signing is a SERIALIZER, not a validator, and that is load-bearing.**
`DefectBase` and `InspectionBase` carry `*_url` fields and are inherited by the
Create/Update *request* bodies. A validator there would have written a signed,
expiring URL into the database on every write. The read schemas redeclare the
fields instead; a test asserts `DefectCreate` / `InspectionUpdate` dump the raw
value.

**The authorisation requirement this memo raised is satisfied structurally.**
The memo warned that moving authorisation to mint time could make a signed URL a
capability leak of its own. Signing happens during response serialisation, which
is only reached *after* the endpoint's existing org-scoping check has run and
decided this caller may see this row. The org check therefore gates the
signature — there is no endpoint that signs an arbitrary caller-supplied key,
and none should be added.

**Coverage was ENUMERATED, not grepped.** Walking every route's response model
found **9** `*_url` fields — 8 now signed, 1 (`OrganizationRead.logo_url`) public
by policy. The earlier grep over `schemas/*.py` over-counted: several `*_url`
fields live only on ingest/request models and must never be signed.

**PR-2 needs no frontend change.** `toPublicUrl` already returns any `http(s)`
value unchanged, so a presigned URL passes straight through. The expiry caveat
this memo raised still stands and is NOT addressed: a URL minted into a
long-lived `<img>`/`<iframe>` or cached by TanStack Query goes stale after
`SIGNED_URL_EXPIRY_SECONDS`. The failure mode is a broken image an hour into a
session, and the fix is a refetch path — worth doing once someone has sat in the
app long enough to see it.

⏭️ **STILL OWED, unchanged by this PR:** does a report PDF actually render in the
app today? If it does, some path other than `toPublicUrl` is serving it and that
path needs finding. PR-1 is correct either way, but the answer decides whether
anything is still broken for customers.


## ✅ THE OWED OBSERVATION IS ANSWERED — 2026-08-18, by the owner, in the app

Signed in, against prod:

| surface | path | result |
|---|---|---|
| inspection report PDF | `object_url` -> S3 direct | **`AccessDenied`** (real key, `terranova-prod-storage-x7k9p2/sites/754ac23a.../inspections/9...`) |
| EPC punch list | `api_pdf` -> `/api/v1/inspections/{id}/punch-list.pdf` | **renders** |

⇒ **No other path serves reports.** There is no `FileResponse`/`StreamingResponse`
anywhere in `app/api/v1/`, and `document_service` marks inspection reports as the
ONLY `object_url` kind — punch lists, invoices and quotes are all `api_pdf`. That
is why the documents hub has been half-working rather than obviously broken, and
why nothing errored server-side: the API returns 200 with a well-formed URL and
the failure happens in the browser, against a different host.

⇒ **Report downloads, defect photos and ortho downloads have been broken in
production since the bucket was scoped on 2026-07-11** — roughly five weeks.

## 🔴 The field-photo gap PR-1 nearly shipped

Checking the defect surface found a hole in PR-1 itself, and it is the more
useful finding: **a URL does not have to live in a `*_url` field to reach the
browser.**

`upload_defect_photo` (`defect_service.py:947`) does not write
`thermal_image_url`. It appends to `correlation_notes` — a bare `list` of JSONB
notes — an entry shaped `{"kind": "field_photo", "url": "s3://..."}`, which
`defects/[id]/page.tsx` and `field-bottom-sheet.tsx` pull out and render.

`correlation_notes` does not end in `_url`, so the name-based guard walked
straight past it. PR-1's first cut signed the defect's thermal and RGB images and
left the field photos beside them unsigned.

**The fix generalises rather than patching the one field.**
`sign_embedded_object_uris` recursively signs any `s3://` string inside a JSON
payload, matched on the URI SCHEME rather than on a key called `url`, and it is
applied to ALL 8 untyped containers a response model exposes — not the subset
someone has reasoned is safe. The walk is a no-op on a payload with no object in
it, so blanket application costs nothing and removes the invitation to reason
wrongly.

🔑 **And a SYMMETRIC guard now exists, because writing this fix caused the exact
bug it guards.** A regex meant for `FeedbackRead.context` matched
`FeedbackCreate.context`; the blanket edit then also signed `AssetCreate.metadata`,
`SiteCreate.settings`, `SubOrgCreate.settings` and `OrganizationCreate.settings`.
Signing a REQUEST body is not a missed protection, it is data corruption — a
service doing `payload.model_dump()` would persist an expiring URL as the
object's identity. `test_no_request_body_field_carries_a_signing_serializer`
enumerates every route's body model and fails on any signed field. It caught all
five; none reached CI.
