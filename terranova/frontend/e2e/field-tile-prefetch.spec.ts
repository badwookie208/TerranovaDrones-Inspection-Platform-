import { test, expect } from '@playwright/test';

import { installApiMocks, TEST_SITE_ID } from './fixtures/api-mocks';
import { signInAsDevUser } from './fixtures/auth';

/**
 * Browser verification for per-site Mapbox tile prefetch on
 * /field/sites/[siteId].
 *
 * The page mounts → useEffect fires → prefetchMapboxTiles() walks zooms
 * 14-16 around the site's defect bbox and dispatches fetch() calls to
 * api.mapbox.com. We intercept those URLs, count them, and assert at
 * least one was requested.
 */

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await installApiMocks(page, {
    centroid: { lng: -115.45, lat: 36.05 },
    defects: [
      { id: 'd-1', lng: -115.5, lat: 36.0 },
      { id: 'd-2', lng: -115.4, lat: 36.1 },
    ],
  });
});

test('field mode warms the Mapbox tile cache for the visited site', async ({
  page,
}) => {
  const mapboxTileUrls: string[] = [];
  await page.route(/mapbox\.com/, (route) => {
    mapboxTileUrls.push(route.request().url());
    return route.fulfill({
      status: 200,
      contentType: 'image/png',
      body: Buffer.from([]),
    });
  });

  await page.goto(`/field/sites/${TEST_SITE_ID}`);

  // FieldTopBar shows the site name once the site query resolves.
  await expect(page.getByText('Test Solar Site')).toBeVisible({
    timeout: 10_000,
  });

  // Wait for the prefetch effect to dispatch — it's async but typically
  // fires within a render tick of the defects query resolving.
  await expect
    .poll(() => mapboxTileUrls.length, { timeout: 10_000 })
    .toBeGreaterThan(0);

  // Sanity-check the URL shape: should be styles/v1/mapbox/satellite-streets-v12.
  expect(
    mapboxTileUrls.some((u) => u.includes('satellite-streets-v12')),
  ).toBeTruthy();
});
