# Prompt 10 — Field Tech Mobile View (Read-Only v1)

**When to run:** After core platform is solid; can defer if customer #1 doesn't need it.
**Purpose:** Make findings actionable in the field.

---

Build a mobile-optimized view for field technicians. This is a separate route, not a responsive squeeze of the desktop UI.

Route: /field/sites/[siteId]

Layout (mobile-first, designed for phones in trucks/on roofs):
- Top bar: site name + back button
- Map view: same Mapbox tiles, defects as colored dots
- Tap a defect → bottom sheet (not modal):
  - Thermal + RGB images (swipe between)
  - Defect type, severity, asset path
  - "Get Directions" button (opens phone's maps app with GPS)
  - "Mark Inspected" button (updates status, requires confirmation)
  - "Add Note" with voice-to-text support
  - "Take Photo" using device camera, uploads to defect's photo gallery

Critical mobile UX:
- Big tap targets (44px min)
- Works offline: cache the current site's data and orthomosaic tiles via service worker; queue actions for sync when back online
- Bright/high-contrast mode for outdoor visibility
- Battery-conscious: no constant polling, no animations

Auth: same Clerk session, but field tech role has a simpler view.

## Acceptance criteria
- Test on actual phone (not just dev tools): iPhone Safari and Android Chrome
- Goes offline mid-session, comes back, syncs cleanly
- One-handed use is comfortable
