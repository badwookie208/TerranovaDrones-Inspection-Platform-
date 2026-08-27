# Technician mobile app (React Native) — 2026-07-02

**Status:** ✅ **SCOPED — top LBDs locked via AskUserQuestion 2026-07-02.** This
is a **multi-phase program**, not a single arc: it needs backend prerequisites
(per-site access control + a mobile sync API) before the app itself. Sub-
decisions + phase-level LBDs are resolved as each phase is scoped. No code yet.

## Source / why

Field technicians need to **find and remediate faults on-site** — walk to each
geolocated defect, see what it is, fix it, and mark it done — often at remote
solar sites with **no cell signal**. A publicly-downloadable native app puts the
inspection findings in the technician's hand with true GPS navigation, robust
offline, and a camera for resolution evidence. It's the **interactive, in-field
sibling of the EPC punch-list** ([`epc-punch-list-arc-2026-07-02.md`](epc-punch-list-arc-2026-07-02.md)): the
punch-list is the offline CSV/PDF artifact; this app is the live version.

## What already exists (reuse — don't rebuild)

- **`/field` mobile-web surface** (`terranova/frontend/src/app/field/sites/[siteId]`):
  a map of geolocated defects + bottom-sheet detail. Proves the flow + the API
  shape; the native app reimplements it in React Native for native GPS/offline/
  camera/push.
- **Offline groundwork**: `map-prefetch` (Mapbox tile prefetch), `offline-queue`
  lib, and `feat/field-tablet-offline-queue` / `feat/field-tablet-auth-code`
  branches.
- **Backend**: `FIELD_TECH` role exists; `PATCH /defects/{id}` (mark resolved);
  defect **photo upload** already exists; org-scoped multi-tenant everywhere.

## Load-bearing decisions (LOCKED 2026-07-02)

- **Auth — Clerk, public app, org + per-site scoped.** Publicly downloadable
  (both app stores; anyone can install). Users sign in with **real
  per-organization credentials** (Clerk — the platform's existing auth; Clerk
  ships an Expo SDK). NOT a throwaway device-code.
- **Toolchain — Expo (managed) + EAS.** EAS Build/Submit to both stores +
  over-the-air updates (ship fixes without store review). Fastest path for a
  solo founder; ejectable to bare RN if a native module demands it.
- **Access — per-site assignment.** A user sees only the sites they're assigned
  to (not all org sites). **Requires a new backend user↔site assignment model +
  enforcement** — a Phase-0 prerequisite.
- **Offline — full offline-first (SQLite).** Local SQLite mirror of the assigned
  sites' defects + map tiles; full read/write offline; a **sync engine** (pull
  on connect, queue mutations, conflict resolution). The robust option for
  no-signal sites.
- **v1 flow — map → detail → navigate → mark resolved → resolution photos.**
  Sign in → pick assigned site (→ inspection) → map of geolocated defects → tap
  for detail (thermal image, severity, recommended action) → hand off to native
  maps for GPS nav → mark resolved **with a before/after photo** (native camera).

## Program decomposition (phase → arcs)

### Phase 0 — Backend prerequisites (own arc, ~2-3 PRs)

- **P0.1 — Per-site access model.** `user_site_assignments` (user_id, site_id)
  table + migration; assignment CRUD (admin-gated); **enforcement** so a
  `field_tech` only reads assigned sites/inspections/defects (extend the
  org-scoping layer). Isolation coverage + tests. *This gates the app's whole
  access story.*
- **P0.2 — Mobile sync API.** Endpoints the app pulls for offline: assigned
  sites + their inspections + defects (with thermal-image URLs), scoped to the
  field_tech; a **delta/changed-since** endpoint for incremental sync; wire
  mark-resolved (reuse `PATCH /defects/{id}`) + resolution-photo upload (reuse
  the defect photo endpoint) into the field_tech scope + rate limits.

### Phase 1 — Mobile app (own arc(s), the bulk of the work)

- **M1 — Expo scaffold** in `terranova/mobile` (monorepo — shared API types):
  Expo Router, Clerk Expo auth (org login), tab nav, EAS config, CI lint/type.
- **M2 — Assigned-site list + inspection pick** (online first, then offline).
- **M3 — Offline-first data layer**: SQLite (expo-sqlite or WatermelonDB/Drizzle)
  mirror + sync engine (pull/queue/conflict) + offline map-tile cache. **The
  hardest, highest-risk piece — scope it as its own arc.**
- **M4 — Map + defect detail**: geolocated defects on a native map
  (react-native-maps or Mapbox RN) + detail (thermal image, severity, action).
- **M5 — Remediation**: GPS nav hand-off (open Apple/Google Maps to coords) +
  mark resolved + before/after resolution photo (camera) → queued to sync.

### Phase 2 — Release

- EAS build + store submission; TestFlight / Play internal testing → production.

## Open sub-decisions (resolve per phase)

1. **Repo location** — lean **monorepo `terranova/mobile`** (shared API types,
   one CI); confirm vs a separate repo.
2. **SQLite layer** — expo-sqlite (raw) vs WatermelonDB (sync-oriented) vs Drizzle.
   Resolve in M3; WatermelonDB is built for exactly this sync problem.
3. **Map SDK** — react-native-maps (native Google/Apple) vs Mapbox RN (matches
   the web's Mapbox tiles + offline packs). Lean Mapbox for offline-tile parity.
4. **Conflict resolution policy** — last-write-wins vs field-level merge for a
   defect resolved by two techs offline. Resolve in M3.
5. **Push notifications** — deferred; not in v1 (Expo Notifications when needed).

## External dependencies (founder actions — start early, long lead times)

- **Apple Developer Program** ($99/yr) + **Google Play Console** ($25 one-time)
  accounts — required before any store submission; Apple review can take days.
- **Mapbox mobile access token** (if Mapbox chosen) + offline-tile plan.
- App name, icon, privacy policy (stores require one), and a support URL.

## Strategic alignment

- **Priority 1 (solar):** core O&M for solar sites — closes the find-and-fix
  loop. ✅
- **Priority 2 (fresh-hire UX):** a phone app IS the fresh-hire-operable
  surface; native, no terminal, offline-tolerant. ✅
- **Priority 3 (robust backend):** per-site access control + a scoped sync API,
  org-isolated + audited, extend the invariants rather than bypass them. ✅

## Recommended next step

Scope **Phase 0** first (per-site access model + sync API) via its own memo +
AskUserQuestion round — the app can't be built correctly until access + sync are
settled. In parallel, the founder starts the Apple/Google account setup (long
lead time).
