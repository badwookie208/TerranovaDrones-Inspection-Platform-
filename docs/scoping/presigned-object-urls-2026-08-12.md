# Presigned object URLs — stop serving customer deliverables from a public bucket

**Status:** **SCOPED, not started.** Blocked on one owner observation (below) and
then on owner sign-off for the arc.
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
