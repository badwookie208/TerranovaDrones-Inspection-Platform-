# Mobile app M4 — map + geolocated defects (offline) — 2026-07-06

**Status:** ✅ **SCOPED — Map SDK LBD locked via AskUserQuestion 2026-07-06.**
PR α is this memo; β.1–β.4 implement it. Parent program:
[technician-mobile-app-2026-07-02.md](technician-mobile-app-2026-07-02.md).
Builds directly on the M3 offline data layer
([mobile-m3-offline-data-layer-2026-07-06.md](mobile-m3-offline-data-layer-2026-07-06.md),
shipped #289/#290/#291/#292) — every screen here reads the SQLite mirror.

## Why now

M3 made the data local. M4 makes it usable the way a tech actually works: a
tech standing in a 420 MW array needs to *see* the faults on a map, tap one to
learn what it is, and — with no signal — have the base map still render. This is
the milestone that turns "a synced list of defects" into "walk to the hotspot."
M5 then adds GPS navigation + mark-resolved (wiring the β.3 `queueResolve`).

## Load-bearing decisions

- **LBD-1 — Map SDK = `@rnmapbox/maps` (Mapbox) with the OfflinePack API.**
  Chosen over expo-maps/react-native-maps because **true offline tiles are the
  requirement** and only Mapbox exposes a first-class offline-download API
  (`OfflineManager.createPack({ bounds, styleURL, minZoom, maxZoom })`); Google/
  Apple have no supported offline-pack story, and a DIY raster cache is
  meaningfully more engineering to build and maintain. Bonus: parity with the
  web app's Mapbox tiles.

  **Consequence (front-load this) — the app leaves Expo Go.** `@rnmapbox/maps`
  is a native module, so local dev + testing now require a **custom dev client
  / EAS dev build**, not Expo Go (which #288 had us running in). β.1 must stand
  up that workflow *before* any map code, because nothing map-related is
  runnable until it exists. This is the single biggest risk in the arc.

- **LBD-2 — Base style = Mapbox Satellite Streets.** Solar techs locate faults
  against the physical array; satellite imagery + a label overlay is the useful
  base. Confirm the exact style URL in β.1; trivial to change.

- **LBD-3 — Offline pack bounds = the site's defect bounding box, padded**
  (fallback to `site.centroid ± ~2 km` when a site has no geolocated defects
  yet), at zoom ~12–18. The mirror has `defect.lat/lng` + `site.lat/lng` only
  (no site boundary polygon), so we derive bounds from what we have. Resolve the
  exact padding/zoom in β.4.

## External dependencies (founder actions — start now, gate β.1/β.4)

- **Mapbox account** + a **public access token** (`EXPO_PUBLIC_MAPBOX_TOKEN`,
  used at runtime) **and** a **secret downloads token** (`MAPBOX_DOWNLOADS_TOKEN`
  with the `DOWNLOADS:READ` scope — the config plugin uses it to fetch the
  native SDK at build time). Without the downloads token the dev build won't
  compile. Mapbox's free tier covers pilot-scale usage.
- **Apple Developer / Google Play** accounts (already flagged in the program
  memo) — a dev build for a physical iPhone needs the Apple account + a
  provisioning profile; Android dev builds are freer.

## Decomposition (arc β)

- **β.1 — Mapbox + dev-build workflow (~setup; the risk-carrier).** Add
  `@rnmapbox/maps` + its config plugin, wire both tokens, switch local dev to an
  EAS dev build (update `eas.json`, README the "how to run" change from Expo Go
  → dev client), and render a bare `MapView` centered on the selected site's
  centroid. Ships nothing user-facing beyond a map tile, but proves the whole
  native toolchain end-to-end.
- **β.2 — Geolocated defect markers (~300–400 LOC).** Read the site's defects
  from the mirror, plot them as markers colored by severity (1–5), and fit the
  camera to their bounds. Empty/no-location defects handled gracefully.
- **β.3 — Defect detail (~300–400 LOC).** Tap a marker → a detail sheet from the
  mirror: thermal image (`thermal_image_url`), severity, Δtemp, recommended
  action, status. Read-only here; M5 adds the resolve action.
- **β.4 — Offline tile pack (~350–450 LOC).** Per-site "Download for offline"
  → `OfflineManager.createPack` over the LBD-3 bounds with a progress indicator
  and an "available offline" state; refresh/evict a stale pack. This is the
  payoff — the map renders with no signal once a pack is down.

## Strategic alignment

- **Priority 1 (solar):** the find-and-fix loop becomes spatial — see the
  hotspot, walk to it. ✅
- **Priority 2 (fresh-hire UX):** a pan/tap satellite map with tappable faults
  is the least-technical possible fault-finding UI; offline packs mean no
  network-error dead-ends in the field. ✅
- **Priority 3 (robust backend):** **no backend change** — every screen reads
  the M3 mirror; the only new surface is Mapbox tiles/packs (third-party). ✅

## Recommended next step

Ship **β.1 first and alone** — the dev-build workflow is the risk. Once the app
boots as a dev client with a live map tile, β.2→β.4 are ordinary feature work on
top of the mirror. Kick off the founder's Mapbox token actions immediately;
β.1 is blocked without the downloads token.
