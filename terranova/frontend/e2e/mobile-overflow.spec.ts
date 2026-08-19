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
  status: 'complete',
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

  // Catch-all LAST — Playwright matches most-recently-registered first, so the
  // specific shapes above win. Anything else gets an empty page, which every
  // list view renders as its empty state.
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
