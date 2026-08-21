# The field app's thermal images expired 15 minutes after sync

**Status:** FIXED — bytes are cached during sync.
**Date:** 2026-08-21
**Domain:** `terranova/mobile/src/lib/db/{sync,thermal-cache,schema,bootstrap,mappers}.ts`,
`src/lib/thermal-fallback.ts`, `src/components/defect-detail-sheet.tsx`.
**Origin:** the owner asked whether anything needed doing on the phone app.

## The defect

Traced at the call chain, not inferred:

`GET /api/v1/field/sites/{id}/sync` → `FieldSyncResponse` → `DefectRead`, whose
`thermal_image_url` is `OptionalSignedObjectUrl` — a **presigned S3 URL with
`SIGNED_URL_EXPIRY_SECONDS = 900`**. The mirror persisted that URL into SQLite,
and `defect-detail-sheet.tsx` rendered `<Image source={{uri}}>`, which fetches at
**render** time. Nothing prefetched the bytes.

⇒ A tech syncs in the truck, drives to the array, and every thermal image 403s
about fifteen minutes later.

🔴 And the fallback copy said *"Thermal image unavailable offline."* — blaming
connectivity for an expired credential. Same shape as the five-week S3 403
mystery (#672): the failure message asserted the wrong cause.

## ⚠️ NOT a regression from #672

Before signing, that field returned the raw stored value — an `s3://` URI, which
`<Image>` cannot load either. Presigning took it from *never worked* to *worked
for 15 minutes*. Genuinely offline it has **never** worked, because only a URL
was ever stored, never the bytes. Do not file this against the presigning arc.

## The fix

Pull the bytes during sync, while the URL is seconds old and the device is by
definition online; store a local file path; render that.

🔑 **A presigned URL is a NEW STRING ON EVERY SYNC** — the signature changes even
when the object does not. So the URL cannot be the cache key; comparing it would
re-download every image on every sync forever. The key is the defect's
`updated_at`, which changes only when the defect does.

Three traps, each now covered by a test that fails without the guard:

* **The upsert would blank the cache.** `defectSet` spreads the server row into
  `ON CONFLICT ... SET`, and `defectToRow` cannot know a local path — so every
  sync would write null over it. `stripLocalCacheColumns` removes both
  device-owned columns, and lives beside them so the rule cannot drift.
* **The retry sweep must be site-scoped, not delta-scoped.** An incremental delta
  carries only defects that CHANGED, so a download that failed once would never
  be retried — the defect is already current and will not reappear. (My first
  cut had this wrong and the comment claimed otherwise.)
* **Extension sniffing must strip the query.** A presigned URL ends
  `?X-Amz-Algorithm=...`; naive sniffing produced
  `d1.png?X-Amz-Algorithm=AWS4-HMAC-SHA256` as a filename.

`SCHEMA_VERSION` 1 → 2, which wipes and re-pulls the mirror by design.

## ✅ Closed: the mobile app is now in CI (#695, merged first)

`ci.yml` had **zero** occurrences of `mobile` — the app's 28 tests and its
`type-check` script had never run in CI since it was written. #695 added the
`jest + tsc (terranova/mobile)` shard and was merged BEFORE this change, so
these 43 tests run in CI on this very PR rather than only on my machine.

The shard was proven red before green: its first commit deliberately failed a
mobile test and the job reported exit 1 *at the jest step*, after `npm ci` and
`tsc --noEmit` had both succeeded. A job that dies at install would also look
red while proving nothing.

⚠️ #695's description originally claimed `package-lock.json` was untracked and
that this had blocked the shard. **False** — it has been tracked since #306; the
check was `git ls-files` run from inside `terranova/mobile/`, which prints paths
relative to the cwd, so a full-path grep matched nothing. The shard could have
been written at any time. Corrected on that PR.
