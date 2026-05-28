import { test, expect } from '@playwright/test';

import { installApiMocks, TEST_SITE_ID } from './fixtures/api-mocks';
import { signInAsDevUser } from './fixtures/auth';

/**
 * Browser verification for the lasso + bulk-select interaction on
 * /sites/[id].
 *
 * - TEST_MODE swaps SiteMap's Mapbox init for a 1:1 pixel→lat/lng stub,
 *   so a lasso drawn at pixels [(50,50),(150,50),(150,150),(50,150)]
 *   becomes a lng/lat polygon over coordinates 50..150 on each axis.
 * - We seed 3 mocked defects: two inside, one outside. After the lasso,
 *   the BulkActionsToolbar should appear with 2 selected.
 */

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await installApiMocks(page, {
    defects: [
      { id: 'd-inside-1', lng: 100, lat: 100 }, // dead center of lasso
      { id: 'd-inside-2', lng: 75, lat: 80 }, // also inside
      { id: 'd-outside', lng: 250, lat: 250 }, // far outside
    ],
  });
});

test('lasso selects defects inside the polygon and opens the bulk toolbar', async ({
  page,
}) => {
  await page.goto(`/sites/${TEST_SITE_ID}`);

  // Top-right Pan/Lasso toggle should be present once the site loads.
  const lassoButton = page.getByRole('button', { name: /Lasso/ });
  await expect(lassoButton).toBeVisible({ timeout: 10_000 });

  // Switch to lasso mode — the SVG capture surface should appear.
  await lassoButton.click();
  const lassoSurface = page.getByRole('application', {
    name: /Lasso selection/,
  });
  await expect(lassoSurface).toBeVisible();

  // Drag a square over the (50..150) region. Coordinates are page-relative;
  // since the LassoOverlay fills its parent, we anchor via its bbox.
  const bbox = await lassoSurface.boundingBox();
  if (!bbox) throw new Error('Lasso surface has no bounding box');
  const px = (x: number) => bbox.x + x;
  const py = (y: number) => bbox.y + y;

  await page.mouse.move(px(50), py(50));
  await page.mouse.down();
  await page.mouse.move(px(150), py(50), { steps: 10 });
  await page.mouse.move(px(150), py(150), { steps: 10 });
  await page.mouse.move(px(50), py(150), { steps: 10 });
  await page.mouse.move(px(50), py(50), { steps: 10 });
  await page.mouse.up();

  // The bulk toolbar shows only when 2+ defects are selected, which is
  // exactly our expectation: d-inside-1 + d-inside-2, not d-outside.
  const toolbar = page.locator('text=/2 (selected|defects)/i').first();
  await expect(toolbar).toBeVisible({ timeout: 5_000 });

  // After completing a lasso, selectionMode should snap back to 'pan'.
  await expect(
    page.getByRole('button', { name: 'Pan', exact: false }),
  ).toHaveAttribute('aria-pressed', 'true');
});
