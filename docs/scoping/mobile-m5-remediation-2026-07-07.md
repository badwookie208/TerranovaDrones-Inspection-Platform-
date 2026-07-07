# Mobile app M5 — remediation (navigate · resolve · photo) — 2026-07-07

**Status:** ✅ **SCOPED — LBDs locked via AskUserQuestion 2026-07-07.** The final
milestone of the technician mobile program: it closes the field loop
*find → navigate → fix → mark done*. Parent program:
[technician-mobile-app-2026-07-02.md](technician-mobile-app-2026-07-02.md).
Builds on M3 (offline mirror + outbound `queueResolve`) and M4 (map + tap-to-
detail).

## Why now

M4 gives a tech the map and the tap-to-detail sheet. M5 makes it actionable:
walk to the fault (GPS), and record the fix (mark resolved + a photo) — all
offline-tolerant, syncing when signal returns. After M5 the app does the whole
job.

## Load-bearing decisions (locked)

- **LBD-1 — Resolution photo is OFFLINE-QUEUED.** Capture writes the image to
  the device filesystem and enqueues an `outbox` row (`op: 'photo'`, defectId,
  local file uri); the drain replays it as a multipart `POST /defects/{id}/
  photos` when back online — the same drain-on-reconnect model as mark-resolved.
  True offline-first (techs work with no signal). Extends the M3 outbox rather
  than adding a parallel mechanism.

- **LBD-2 — Photo capture = `expo-image-picker` (`launchCameraAsync`).** Not a
  custom `expo-camera` UI. It launches the OS camera, handles the permission,
  and returns a local file uri — the least-code, most-robust path for a field
  MVP. (Compress/resize on capture to stay well under the 20 MB server cap.)

- **LBD-3 — GPS is a hand-off, not in-app navigation.** Open the device's Maps
  app at the defect's coordinates via `Linking` (a universal Google-Maps query
  URL works on both platforms; `geo:`/`maps:` as platform fallbacks). No
  turn-by-turn in-app.

- **LBD-4 — Mark-resolved reuses M3 `queueResolve`.** It already writes the
  outbox `resolve` op (`PATCH /defects/{id}` status→resolved) + optimistic
  mirror update, with LWW reconcile on the next pull. M5 just adds the button.

## Inherited contracts (do not re-litigate)

- `PATCH /api/v1/defects/{id}` — status→`resolved`; backend stamps `resolved_at`
  on the transition. Already wired via `queueResolve` (M3 β.3).
- `POST /api/v1/defects/{id}/photos` — **multipart** `file`; `require_role
  ("field_tech","admin")`; ≤20 MB; jpeg/png/heic/heif/webp; HEIC→JPEG converted
  server-side; appends a `field_photo` entry to the defect's `correlation_notes`.

## Decomposition (arc β)

- **β.1 — Navigate + mark-resolved (~300–400 LOC).** In the detail sheet: a
  **Navigate** button (`Linking` → Maps at the defect lat/lng) and a **Mark
  resolved** button → `queueResolve(defectId)` + optimistic close/refresh.
  Requires adding `lat/lng` to `getDefectDetail` (the nav needs coordinates).
  Ships the core loop; no camera yet.

- **β.2 — Offline-queued resolution photo (~350–450 LOC).** Add `expo-image-
  picker`; a **Add photo** action captures + compresses, writes the file to
  app storage, and enqueues an outbox `photo` op. Extend `drainOutbox` to
  replay `photo` ops via multipart upload (delete the local file on success).
  Surface a per-defect "N photo(s) pending upload" state (mirrors the existing
  pending-resolve count).

## Strategic alignment

- **Priority 1 (solar O&M):** completes the remediation half of find-and-fix. ✅
- **Priority 2 (fresh-hire UX):** tap → Navigate → snap a photo → Resolve is a
  four-tap flow; no forms, no terminal. ✅
- **Priority 3 (robust backend):** no backend change — reuses the existing
  defect PATCH + photo endpoints; the outbox keeps writes ordered + offline-
  durable. ✅

## Recommended next step

Ship **β.1** (Navigate + Mark resolved) — it makes the app do the core job with
minimal new surface. Then β.2 (offline photo), which is the one architecturally
new piece (binary outbox + multipart replay).
