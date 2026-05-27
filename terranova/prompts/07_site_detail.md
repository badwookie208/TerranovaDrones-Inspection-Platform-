# Prompt 07 — Site Detail with Heatmap-First View

**When to run:** After dashboard is shipped.
**Purpose:** Build the main working view where users investigate defects.

---

Build the site detail page — what the user sees when they click a site from the dashboard.

Layout:
- Full-screen Mapbox GL map showing the site's orthomosaic as a tile layer
- Defects overlaid as colored circles via Deck.gl ScatterplotLayer (color by severity: green=1-2, yellow=3, orange=4, red=5)
- Top-left: site name, MW, last inspection date, "Inspect" button
- Top-right: severity legend, layer toggles (thermal/RGB/satellite base)
- Left rail (collapsible): defect list with search + filters
- Click a defect on map OR list → slide-over panel from right with:
  - Thermal image
  - RGB image
  - Defect type, severity, estimated power loss, estimated annual loss
  - Asset hierarchy (Inverter X > Combiner Y > String Z > Module W)
  - Status dropdown (new/acknowledged/work_ordered/resolved)
  - Notes field
  - "Export to Work Order" button (just generates a PDF/CSV for now)
  - "Create Ticket" button (stubbed, shows toast "Coming soon")

Critical UX:
- Clicking between defects updates the slide-over panel without closing it
- Bulk select mode: shift-click or lasso-select multiple defects → bulk actions toolbar appears
- Keyboard shortcuts: J/K to navigate defects, A to acknowledge, E to export
- Map state (zoom, pan) persists when navigating away and back

Performance:
- Must handle 10,000+ defects on the map without jank (use Deck.gl, not React markers)
- Orthomosaic loads progressively via tiled COG (cloud-optimized GeoTIFF) — set this up in the ingestion pipeline if not already

## Acceptance criteria
- Load 420MW site test data with all defects, performance feels instant
- Clicking around 50 defects in 30 seconds is smooth
- Slide-over panel and map state work as described
- Take a screenshot recording (10 sec) and save to /docs/demos
