# Mobile responsive arc — the app had no navigation on a phone

**Status:** PR-1/2/3 MERGED and deployed. A design pass on the map controls +
touch targets is in flight. Detail-route guard coverage is partial.
**Date:** 2026-08-19
**Domain:** `terranova/frontend/src/components/{sidebar,nav-links,mobile-nav}.tsx`,
`app/(app)/layout.tsx`, `app/(app)/sites/[id]/page.tsx`,
`components/site-detail/defect-list-rail.tsx`, and three e2e specs.
**Origin:** the owner opened the app on a phone to upload a field photo and
found it unusable.

## The headline

**The customer app had NO navigation below 1024px.** `sidebar.tsx` was
`hidden lg:flex` and nothing replaced it, so all 17 destinations were reachable
only by typing a URL. Not a cosmetic problem — a structural one.

Only 23 of ~180 components used any responsive breakpoint.

## 🔑 The reusable lesson: nothing ran at phone width

Every Playwright spec used Desktop Chrome. That single fact is why the missing
nav, and later a 230px map, sat there invisibly. **A grep for `grid-cols-N`
found 11 "unguarded" grids of which most were fine** — `<dl>` label/value pairs
read perfectly at 390px — **and missed both real defects.** Class-name
inspection is not a substitute for rendering the page at the size in question.

## What shipped

| PR | change |
|---|---|
| **#674** | `MobileNav` — `lg:hidden` bar + left drawer. Nav entries extracted to `nav-links.tsx`, shared by both surfaces |
| **#675** | Overflow guard over 11 routes at 390×844, + two real crash fixes |
| **#676** | `sites/[id]` stacks rail above map below `lg`; guard extended to that route |

## 🔴 What the measurement found that the grep could not

Populating the guard's stubs with realistic rows white-screened three routes:

* `/documents` — `KIND_META[doc.kind].icon` **and** `.label`
* `/notifications` — `LINK_FOR_KIND[item.kind](item)`
* `/inspections` — `i.site_id.slice(0, 8)`

The first two are fixed. Both index a lookup table by a **server-owned enum** and
dereference unchecked, so ONE unrecognised row takes down the whole list. The
backend deploys independently and **sat 7 days ahead of the frontend this week**,
so "backend ships a new kind first" is a normal state. See
[[reference-render-deploy-silent-failure]].

The third was NOT fixed: `site_id` is non-nullable in `InspectionRead`, so a
missing one is a fixture bug and guarding it would defend against something the
contract forbids.

## ⛔ Four tests that passed while proving nothing

Every one was caught by mutating, never by a green run:

1. **Overflow suite with `items: []`** — all 11 routes passed. An EMPTY list
   cannot overflow; it proved only that empty states fit.
2. **Duplicate-testid test** — asserted `toHaveCount(0)` under stubs where the
   account was not a pilot and had no unread notifications, so neither element
   rendered. It SURVIVED the mutant that removed the testid suffix entirely.
3. **The `.label` half-fix** — patching `KIND_META[...].icon` left its twin in
   the same file, still crashing.
4. **Rail-width-only stacking assertion** — reverting the container to a hard
   `flex` row kept it true, because a full-width rail in a flex row squeezes the
   map to nothing instead of stacking. Fixed by asserting the MAP is full width
   too AND starts below the rail.

⇒ **Geometry assertions beat fit assertions.** A 320px rail beside a 230px map
fits inside 390px perfectly well and is still unusable.

## ⏭️ Open

* **The guard only visits routes needing no id.** That is exactly how the
  `sites/[id]` defect survived. `/defects/[id]` and `/inspections/[id]` are
  still uncovered — the same structural blind spot, one layer down.
* **Map control column** — four translucent panels over the map's top-right.
  Design pass in flight.
* **Touch targets** — unmeasured; severity/status filter chips are the likely
  offenders.
* `/field/*` was ALREADY built for phones (no sidebar, forced light theme for
  outdoor readability, service worker). It was never the broken surface — the
  main `(app)` group was.
