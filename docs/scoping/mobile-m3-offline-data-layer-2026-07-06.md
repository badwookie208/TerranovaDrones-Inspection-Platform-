# Mobile app M3 — offline-first data layer — 2026-07-06

**Status:** ✅ **SCOPED — top LBDs locked via AskUserQuestion 2026-07-06.** This
is the arc the program memo flagged as *"the hardest, highest-risk piece — scope
it as its own arc."* PR α is this memo; β.1–β.3 implement it. Parent program:
[technician-mobile-app-2026-07-02.md](technician-mobile-app-2026-07-02.md);
backend contract: [mobile-app-phase0-access-sync-2026-07-02.md](mobile-app-phase0-access-sync-2026-07-02.md).

## Why now

Phase 0 (per-site access + delta sync API) and Phase 1 M1 (scaffold) + M2
(assigned-site list + site route) shipped (#279–#288). M2 reads the site list
over the network; the app is not yet usable at a remote site with no signal —
the whole point of the program ("a tech shows up at a solar farm 40 miles from
pavement, sees the geolocated defects, fixes them, marks them done — offline").
M3 makes the data local: a SQLite mirror the UI reads from, kept fresh by a sync
engine that pulls the Phase-0 delta and queues outbound edits. M4 (map) and M5
(remediation) build on top of the mirror; nothing above M3 is correct until the
data layer is.

## Load-bearing decisions (locked)

- **LBD-1 — Local store = `expo-sqlite` + Drizzle ORM.** Not WatermelonDB.
  Rationale: the server delta contract already exists and is ours
  (`GET /api/v1/field/sites/{site_id}/sync?since=<cursor>` → `{cursor, site,
  inspections[], defects[], deleted_ids[]}`, `updated_at` high-watermark). We
  own the sync protocol; a hand-written pull/merge loop maps to it 1:1 with no
  adaptation. WatermelonDB's `synchronize()` expects its own change shape, adds
  a Babel-decorator model layer + its own migrations — framework we'd bend to a
  3-table problem (sites / inspections / defects). Drizzle gives typed schema +
  typed queries + lightweight migrations over raw `expo-sqlite`, which keeps
  M4/M5 schema growth safe without the ORM weight. Raw `expo-sqlite` alone was
  rejected: no typing/migration ergonomics, most foot-guns over three
  milestones.

- **LBD-2 — Conflict resolution = row-level last-write-wins.** The server
  `updated_at` is the arbiter. On pull, a row whose server `updated_at` is newer
  than the local copy overwrites the local row; a local row with a pending
  queued edit stays until its `PATCH` lands, after which the next pull reconciles
  it via the same rule. Field-level merge is deferred: v1's only mutable field
  surface is a defect's resolution (status → resolved, `resolved_at`,
  resolution photo, notes), techs work disjoint site assignments (P0.1
  `visible_site_ids`), and simultaneous partial edits to one defect are a corner
  we don't pay for yet. Revisit if two-tech-one-defect collisions actually bite.

- **LBD-3 — Offline map-tile cache is OUT of M3, deferred to M4.** Tile caching
  depends on the still-open Map SDK sub-decision (Mapbox RN vs
  react-native-maps); bundling it here would force that call early and blow M3
  past the small-bite size. M3 = data mirror + sync engine (+ thermal-image blob
  cache, which the mirror needs regardless of map SDK). Tiles land with the map
  in M4.

## Inherited contract (from Phase 0 — do not re-litigate)

- Delta endpoint: `GET /api/v1/field/sites/{site_id}/sync?since=<ISO-8601>`;
  omit `since` for a full initial sync. `field_tech` must have the site in
  `visible_site_ids` or 404. Response `FieldSyncResponse`: `cursor` (datetime
  high-watermark), `site` (SiteRead), `inspections` (InspectionRead[]),
  `defects` (DefectRead[]), `deleted_ids` (defect UUID tombstones; empty in v1).
- Cursor type = server `updated_at` high-watermark with `>=` + client-side
  de-dup (Phase-0 D-c). The mirror stores the last cursor **per site** in
  `sync_meta`.
- Outbound: mark-resolved reuses `PATCH /api/v1/defects/{id}`; resolution photo
  reuses the defect photo endpoint — both already in the `field_tech` scope +
  rate limits (P0.2). M3 queues them; the actual mark-resolved UI is M5.

## Decomposition (arc β)

- **β.1 — Mirror schema + cursor store (~300–400 LOC).** Add `expo-sqlite` +
  `drizzle-orm` (+ dev `drizzle-kit`). Define local tables mirroring the Read
  models — `sites`, `inspections`, `defects` (columns limited to what M4/M5
  render: id, fk ids, name/status/severity, `location` lat/lng, `delta_temp_c`,
  `thermal_image_url`/`rgb_image_url`, `resolved_at`, `recommended_action`,
  `notes`, `updated_at`) — plus `sync_meta` (site_id → last cursor) and an
  `outbox` table (defect_id, op, payload, queued_at) reserved for β.3. Bootstrap
  the DB + a typed `db` handle in `src/lib/db`. No network yet. Unit-testable
  schema + upsert helpers.

- **β.2 — Pull sync engine + wire the UI to the mirror (~350–450 LOC).**
  `syncSite(siteId, token)`: read last cursor from `sync_meta`, call the delta
  endpoint, upsert rows where server `updated_at` ≥ local (LBD-2), delete
  `deleted_ids`, persist the new cursor — all in one transaction. A `syncAll()`
  loops assigned sites. Repoint `useAssignedSites` + the site route to read from
  the mirror (offline-first: render local immediately, sync in the background,
  surface a "last synced" state). This is where the app first works offline.

- **β.3 — Outbound mutation queue + LWW reconcile (~300–400 LOC).** On a local
  defect edit (mark-resolved), write to `outbox` + optimistically update the
  mirror row. A drain replays queued `PATCH /defects/{id}` on reconnect; on
  success the next pull reconciles via LWW (server `updated_at` wins). Handles
  the offline-edit-then-sync path end-to-end. (The mark-resolved *UI* is M5;
  β.3 delivers the mechanism + a thin test harness.)

## Strategic alignment

- **Priority 1 (solar):** the offline mirror is what makes remote-site O&M
  actually work — closes the find-and-fix loop where there's no signal. ✅
- **Priority 2 (fresh-hire UX):** offline-first means the app never shows a
  tech a spinner-of-death or a network error at the array; it shows the last
  synced data and reconciles quietly. ✅
- **Priority 3 (robust backend):** no backend change — M3 consumes the Phase-0
  contract as-built; the sync engine respects the `field_tech` scope + rate
  limits rather than working around them. ✅

## Recommended next step

Ship **β.1** (schema + cursor/outbox store) — it unblocks β.2 and β.3 and has no
network surface to get wrong. Then β.2 (the offline-first payoff), then β.3
(outbound). Map SDK decision + offline tiles are M4's problem, opened when β.3
lands.
