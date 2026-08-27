# Strategic direction (successor) — 2026-07-03

**Status:** owner-set strategic direction. **Extends** (does not
supersede) [`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md). The three priorities in
that memo still stand; this memo **adds a fourth** and records the
native-app decision. **Read the 2026-06-23 memo first, then this one.**
**Date:** 2026-07-03.
**Driver:** Founder-set direction during the 2026-07-03 session, after
the technician mobile-app Phase 0 + M1/M2 landed and the web-vs-native
question was settled in favour of native.

## Why a successor memo

The 2026-06-23 memo named three priorities and said, explicitly, that
when the priorities themselves change we write a successor rather than
amend in place. The field-technician **mobile app** is a genuinely new
product surface with a genuinely new persona — the on-site technician —
who did not exist as a first-class user when the original three
priorities were written. Priority 2 there is scoped **"operator-side
specific"** (the drone operator on the Qt GUI). The field technician is
a *different person, on a different device, in a different environment*,
and needs their own bar.

## The new priority

### 4. Field-technician ease-of-use — no-computer, no-engineering-background

**The person who uses the mobile app in the field typically has no
computer knowledge and no engineering background.** They are a hands-on
site worker sent to find and remediate faults. If the app lets *that*
person succeed at their job, the customer sees value delivered on-site —
and **that is how we win bids and renew contracts.** The technician's
success is not a UX nicety; it is the point of the sales motion.

This is the field-side sibling of Priority 2's operator bar, but the
constraints are harder because the environment is worse:

Concretely, the mobile app must assume the technician:
- **Has never used a technical app** and will not read a manual. The
  happy path must be obvious on first open, with zero training.
- **Is wearing gloves, in direct sun, possibly one-handed.** Large touch
  targets, high-contrast, glare-legible; no tiny controls, no precision
  gestures, no dense tables.
- **Has little or no signal on site.** Offline-first is non-negotiable
  (this is the reason native won — see below). The app must work fully
  with the network off and reconcile later; it must never block the
  tech on a spinner.
- **Types as little as possible.** Prefer tap-to-select, photo, and
  location over free-text. No form the tech "fills out" if a tap will do.
- **Should never see jargon, a stack trace, an ID, or a config screen.**
  Errors read in plain language ("No signal — your work is saved and
  will sync when you're back online"), not HTTP codes or exceptions.
- **Is guided, not navigated.** The app tells them the next fault to
  find, walks them to it, and confirms it's fixed — a linear, guided
  flow, not a toolbox they must assemble a workflow from.
- **Measures success as "found the fault, fixed it, moved on."** Every
  screen earns its place against that one job. If a control doesn't help
  locate, remediate, or record a fault, it doesn't belong on the tech's
  surface.

**Where this priority does NOT apply:** the web admin/assignment UI that
supervisors use to assign sites to techs is not the tech's surface — it
targets the same non-technical-but-desk-bound audience as the customer
frontend. This priority is specifically the *on-site phone app*.

## Decision recorded: native, not web/PWA

The app stays **native (React Native / Expo)**, not a web/PWA, and the
reason is Priority 4, not raw accuracy:

- On **raw GPS accuracy**, web and native are equivalent — both read the
  same phone GNSS (~3–5 m), and neither pinpoints an individual module
  by GPS alone. Module-level identification comes from the inspection
  data's array topology (row / table / string index) rendered on a map,
  which either platform can do.
- Native wins on the things Priority 4 actually needs in the field:
  **robust offline-first** (SQLite mirror + bundled map tiles vs. a
  fragile service-worker/IndexedDB story), **sustained/background GPS**
  while walking rows, **headroom for an external Bluetooth RTK/SBAS
  receiver** (the only real path to module-level precision, and
  realistically native-only), and stronger camera + secure credential
  storage.
- The mobile dev-loading friction we hit (loading the JS bundle over
  flaky phone Wi-Fi during development) is **not** a signal against
  native — a shipped native app embeds the bundle in the build; there is
  no over-the-air bundle download in the field.

## How Priority 4 relates to the other three

- **Priority 1 (solar + substation):** the app is a solar/substation O&M
  tool — direct amplifier. It's the interactive sibling of the EPC
  punch-list on the in-focus verticals.
- **Priority 2 (operator UX bar):** same "no-computer-experience" spirit,
  different persona/device. The two bars are siblings; neither replaces
  the other. Operator = Qt GUI in the office; technician = phone in the
  field.
- **Priority 3 (robust backend):** unchanged and load-bearing. The app is
  a thin client over backend endpoints that already carry multi-tenant
  isolation + per-site access control (`visible_site_ids`) + drift-guard
  coverage. New app features surface on the backend first, as always.

Ordering is not strict ranking — these are four lenses that weight every
queued item. Priority 4 has outsized **commercial** weight because it
sits directly on the bid/contract-win path.

## Anti-priorities for the app (explicit "do NOT")

- Do NOT put anything on the technician's surface that assumes computer
  or engineering literacy — no config screens, env vars, IDs, raw
  coordinates, HTTP errors, or dense data grids.
- Do NOT make the field flow depend on connectivity. Offline is the
  default assumption, not the fallback.
- Do NOT add a feature to the tech app that doesn't serve
  find-fault → navigate → remediate → record. Supervisor/admin features
  belong on the web surface, not the phone.
- Do NOT treat the mobile app as out-of-scope for backend invariants —
  per-site access control, isolation tests, and audit coverage apply.

## Cross-references

- [`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md) — the three priorities this memo
  extends; Priority 2 there is the operator-side UX bar this parallels.
- [`technician-mobile-app-2026-07-02.md`](technician-mobile-app-2026-07-02.md) — the mobile app program scope
  (v1 flow: map → detail → navigate → resolve + photos).
- [`mobile-app-phase0-access-sync-2026-07-02.md`](mobile-app-phase0-access-sync-2026-07-02.md) — Phase 0 access model
  + sync API the app is a client of (incl. D-b tombstones, #286).
- [`epc-punch-list-arc-2026-07-02.md`](epc-punch-list-arc-2026-07-02.md) — the batch/report sibling of the
  interactive field app.
