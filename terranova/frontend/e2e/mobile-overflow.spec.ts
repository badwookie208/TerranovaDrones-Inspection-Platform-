import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * No page may scroll HORIZONTALLY at phone width.
 *
 * Sideways scroll is the single most legible symptom of a broken mobile layout:
 * something is wider than the viewport and the user drags the whole page around
 * to read it. This measures every top-level route at 390px rather than
 * inspecting class names, because a grep for `grid-cols-3` finds eleven
 * candidates of which most are fine (a two-column dt/dd list reads perfectly at
 * 390px) and misses whatever actually overflows.
 *
 * 🔑 THE RENDER ASSERTION IS NOT OPTIONAL. A page that crashed or never
 * populated has nothing wide in it, so it cannot overflow — it would PASS. Each
 * case asserts the page produced real content BEFORE measuring, or the whole
 * suite is a check that cannot fail.
 */

const NOW = new Date().toISOString();
const PHONE = { width: 390, height: 844 };

/** Every top-level route in the (app) group that needs no id in the path. */
const ROUTES = [
  '/dashboard',
  '/sites',
  '/substations',
  '/inspections',
  '/reports',
  '/documents',
  '/quotes',
  '/invoices',
  '/notifications',
  '/settings',
  '/help',
] as const;

/**
 * A populated page with a broad superset of the fields the list views read, and
 * deliberately LONG strings.
 *
 * 🔑 An EMPTY list cannot overflow. The first version of this suite stubbed
 * every endpoint with `items: []` and all eleven routes passed — proving only
 * that empty states fit, which was never in doubt. Rows with realistic text are
 * what put width on the page.
 */
const ROW = (i: number) => ({
  id: `00000000-0000-0000-0000-00000000000${i}`,
  // Required by InspectionRead, and `/inspections` calls .slice() on it. A
  // missing one is a fixture bug, not an app bug - the schema forbids null, so
  // guarding it in the page would be defending against something the contract
  // already rules out.
  site_id: `00000000-0000-0000-0000-0000000000a${i}`,
  inspection_id: `00000000-0000-0000-0000-0000000000b${i}`,
  // Enum values the frontend DOES know, so this suite measures layout rather
  // than re-testing the unknown-kind fallbacks (mobile-nav-crashes covers those).
  kind: 'report',
  target_id: `00000000-0000-0000-0000-0000000000c${i}`,
  read: false,
  name: `Permian Basin Block ${i} — West Texas Utility Array`,
  site_name: `Permian Basin Block ${i} — West Texas Utility Array`,
  title: `Inspection report v${i} for Permian Basin Block ${i}`,
  location_text: '31.9686, -102.0779 — Midland County, Texas, USA',
  vertical: 'solar',
  status: 'new',
  capacity_mw: 420.5,
  module_count: 1250000,
  commissioned_date: NOW,
  created_at: NOW,
  updated_at: NOW,
  issued_at: NOW,
  inspection_date: NOW,
  defect_count: 1234,
  severity: 5,
  amount_usd: 125000.5,
  total_usd: 125000.5,
  recommended_action:
    'Critical hotspot — isolate string and replace module before the EPC warranty window closes',
  message: 'A notification message long enough to exercise wrapping on a narrow viewport.',
  email: 'a-fairly-long-address@customer-organisation.example.com',
});

const FULL_PAGE = {
  items: [1, 2, 3].map(ROW),
  total: 3,
  page: 1,
  page_size: 50,
};

async function stubApi(page: Page) {
  await page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: '00000000-0000-0000-0000-0000000000bb',
        email: 'admin@test.dev',
        full_name: 'Admin Tester',
        role: 'admin',
        is_platform_staff: false,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );

  await page.route('**/api/v1/pilot/me', (route: Route) =>
    route.fulfill({
      status: 401,
      contentType: 'application/json',
      body: JSON.stringify({ error: { code: 'UNAUTHORIZED', message: 'no' } }),
    }),
  );

  await page.route('**/api/v1/notifications/unread-count', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ unread_count: 0 }),
    }),
  );

  // 🔴 Catch-all registered LAST, which means it WINS: Playwright matches the
  // most-recently-registered route first. The specific shapes above are
  // therefore shadowed by it. That is harmless for these assertions - the
  // catch-all's paginated body is enough for the layout to mount - but it is
  // not what it looks like, and a stub added above expecting to take effect
  // will silently do nothing. Register anything that must win AFTER this.
  await page.route('**/api/v1/**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(FULL_PAGE),
    }),
  );
}

/** Horizontal overflow in CSS pixels. <= 0 means the page fits. */
async function horizontalOverflow(page: Page): Promise<number> {
  return page.evaluate(() => {
    const doc = document.documentElement;
    return Math.max(doc.scrollWidth, document.body.scrollWidth) - doc.clientWidth;
  });
}

test.describe('phone viewport', () => {
  test.use({ viewport: PHONE });

  test.beforeEach(async ({ page }) => {
    await signInAsDevUser(page);
    await stubApi(page);
  });

  for (const route of ROUTES) {
    test(`${route} does not scroll sideways`, async ({ page }) => {
      await page.goto(route);

      // Proof of life. Without it a blank or crashed page passes trivially:
      // the mobile nav is the one element guaranteed to be on every (app)
      // page, and its presence means the layout mounted and auth resolved.
      await expect(page.getByTestId('mobile-nav-trigger')).toBeVisible();
      // …and something below the chrome actually rendered.
      await expect(page.locator('main')).not.toBeEmpty();

      const overflow = await horizontalOverflow(page);
      expect(
        overflow,
        `${route} is ${overflow}px wider than a ${PHONE.width}px viewport`,
      ).toBeLessThanOrEqual(0);
    });
  }
});


/**
 * Detail routes, which the loop above cannot reach because they need an id in
 * the path.
 *
 * 🔴 THAT GAP IS WHY THIS EXISTS. `/sites/[id]` split its defect rail and map
 * with a bare `flex h-full` and no breakpoint, so at phone width a 320px rail
 * left roughly 230px of map and the control column blanketed what was left. The
 * top-level suite was all green throughout — it simply never visited the page.
 */
const SITE_ID = '00000000-0000-0000-0000-0000000000a1';

const SITE_DETAIL = {
  id: SITE_ID,
  name: 'Permian Basin Block 087 — West Texas Utility Array',
  vertical: 'solar',
  capacity_mw: 420.5,
  module_count: 1250000,
  location_text: '31.9686, -102.0779 — Midland County, Texas, USA',
  centroid: { lat: 31.9686, lng: -102.0779 },
  commissioned_date: NOW,
  created_at: NOW,
  updated_at: NOW,
  settings: {},
};

test.describe('phone viewport — detail routes', () => {
  test.use({ viewport: PHONE });

  test.beforeEach(async ({ page }) => {
    await signInAsDevUser(page);
    // Specific first, so it wins over the catch-all registered inside stubApi.
    await page.route(`**/api/v1/sites/${SITE_ID}`, (route: Route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(SITE_DETAIL),
      }),
    );
    await stubApi(page);
  });

  test(`/sites/${SITE_ID} does not scroll sideways`, async ({ page }) => {
    await page.goto(`/sites/${SITE_ID}`);

    await expect(page.getByTestId('mobile-nav-trigger')).toBeVisible();
    // The rail is the half most likely to force width; prove it rendered.
    await expect(page.getByTestId('defect-rail-count')).toBeVisible();

    const overflow = await horizontalOverflow(page);
    expect(
      overflow,
      `/sites/[id] is ${overflow}px wider than a ${PHONE.width}px viewport`,
    ).toBeLessThanOrEqual(0);
  });

  test('the defect rail and the map STACK rather than splitting the width', async ({
    page,
  }) => {
    // Overflow alone would not catch the real defect: a 320px rail beside a
    // 230px map fits inside 390px perfectly well and is still unusable. Assert
    // the geometry instead — the rail must span the viewport, not a third of it.
    await page.goto(`/sites/${SITE_ID}`);
    await expect(page.getByTestId('defect-rail-count')).toBeVisible();

    const rail = page.getByTestId('defect-rail-count').locator('xpath=ancestor::div[contains(@class,"bg-card")][1]');
    const railBox = await rail.boundingBox();
    expect(railBox, 'the rail should have a box').not.toBeNull();
    expect(
      railBox!.width,
      `rail is ${railBox!.width}px wide inside a ${PHONE.width}px viewport - it is beside the map, not above it`,
    ).toBeGreaterThan(PHONE.width * 0.9);

    // 🔴 Rail width ALONE is not enough, and a mutant proved it: with the
    // container left as a hard `flex h-full` row, a full-width rail simply
    // squeezes the map to nothing and every assertion above still holds. The
    // map has to be full width TOO, and it has to start BELOW the rail — which
    // is what "stacked" actually means.
    const map = page.locator('main .relative.flex-1').first();
    const mapBox = await map.boundingBox();
    expect(mapBox, 'the map pane should have a box').not.toBeNull();
    expect(
      mapBox!.width,
      `map pane is ${mapBox!.width}px wide - it is sharing the row with the rail`,
    ).toBeGreaterThan(PHONE.width * 0.9);
    expect(
      mapBox!.y,
      'the map should start below the rail, not beside it',
    ).toBeGreaterThanOrEqual(railBox!.y + railBox!.height - 1);
  });
});


/**
 * Selecting a defect — the state the suite never reached.
 *
 * 🔴 `DefectSlideOver` was `w-[420px] shrink-0` and, since the page container
 * became `flex-col` below `lg`, it sat as a third pane in a 390px column and
 * pushed the viewport sideways. Every overflow case above stayed GREEN the
 * whole time, because none of them ever tapped a defect. Coverage that stops at
 * the default state of a page is not coverage of the page.
 */
test.describe('phone viewport — with a defect selected', () => {
  test.use({ viewport: PHONE });

  test.beforeEach(async ({ page }) => {
    await signInAsDevUser(page);
    await page.route(`**/api/v1/sites/${SITE_ID}`, (route: Route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(SITE_DETAIL),
      }),
    );
    await stubApi(page);
    // Registered AFTER stubApi on purpose: Playwright matches the
    // most-recently-registered route first, so a specific shape must come after
    // the catch-all to win. `AssetPath.crumbs` is REQUIRED by the schema, and
    // the catch-all's paginated shape has no `crumbs` at all - which crashed
    // the slide-over on `pathData?.crumbs.length`. That is a fixture bug, not
    // an app bug: guarding `crumbs` would defend against something the contract
    // forbids.
    await page.route('**/api/v1/defects/*/asset-path', (route: Route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          defect_id: '00000000-0000-0000-0000-000000000001',
          crumbs: [],
        }),
      }),
    );
    await page.goto(`/sites/${SITE_ID}`);
  });

  test('opening a defect does not push the page sideways', async ({ page }) => {
    const row = page.getByTestId('defect-row').first();
    // Proof the fixture actually produced a selectable row - without this the
    // test would pass on a page with no defects at all.
    await expect(row).toBeVisible();
    await row.click();

    await expect(page.getByRole('heading', { level: 2 })).toBeVisible();

    // ⚠️ WEAK ON ITS OWN, kept because it is nearly free. `(app)/layout.tsx`
    // renders `<main className="flex-1 overflow-hidden">`, so a child wider than
    // the viewport is CLIPPED rather than scrolled and `scrollWidth` never
    // grows. That is why an over-wide slide-over sat here undetected. The
    // geometry assertion in the next test is what actually catches it.
    const overflow = await horizontalOverflow(page);
    expect(
      overflow,
      `selecting a defect made the page ${overflow}px wider than ${PHONE.width}px`,
    ).toBeLessThanOrEqual(0);
  });

  test('the slide-over covers the viewport rather than squeezing beside it', async ({
    page,
  }) => {
    // Overflow alone is not enough: a 390px-capped pane beside the map would fit
    // and still be unusable. Assert it spans the width, as an overlay does.
    const row = page.getByTestId('defect-row').first();
    await expect(row).toBeVisible();
    await row.click();

    const aside = page.locator('aside[aria-labelledby="defect-slide-title"]');
    await expect(aside).toBeVisible();
    const box = await aside.boundingBox();
    expect(box, 'the slide-over should have a box').not.toBeNull();

    // 🔴 BOTH BOUNDS, and the upper one is the one that bites. A lower bound
    // alone ("wider than 90% of the viewport") is satisfied by the 420px pane
    // this fix exists to remove - 420 > 351. All three mutants survived the
    // first version of this assertion for exactly that reason.
    expect(
      box!.width,
      `slide-over is ${box!.width}px inside a ${PHONE.width}px viewport - wider than the screen`,
    ).toBeLessThanOrEqual(PHONE.width);
    expect(
      box!.width,
      `slide-over is only ${box!.width}px - it is sharing the width, not covering it`,
    ).toBeGreaterThan(PHONE.width * 0.9);

    // 🔴 Width is not enough either. Dropping just `max-lg:fixed` leaves a
    // full-width panel STACKED below the rail and the map - correct width, and
    // pushed off the bottom of the screen, so tapping a defect appears to do
    // nothing. That mutant survived both width bounds. The panel has to be ON
    // SCREEN, which is what an overlay guarantees and a third flow pane does not.
    await expect(aside).toBeInViewport({ ratio: 0.5 });

    // It is meant to COVER the screen, not take a share of it. Dropping only
    // `max-lg:fixed` leaves a full-width, on-screen, correctly-sized panel
    // occupying the lower half with the map squeezed to nothing - it passes
    // every assertion above. Height is what separates an overlay from a third
    // pane in the flow.
    expect(
      box!.height,
      `slide-over is ${box!.height}px tall in an ${PHONE.height}px viewport - it is a pane, not an overlay`,
    ).toBeGreaterThan(PHONE.height * 0.9);
  });
});
