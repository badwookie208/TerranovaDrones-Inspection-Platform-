import { test, expect } from '@playwright/test';

import {
  installApiMocks,
  TEST_SITE_ID,
  type MockDefect,
} from './fixtures/api-mocks';
import { signInAsDevUser } from './fixtures/auth';

/**
 * C1 PR-6 / gap-review C3: `GET /api/v1/defects` caps `page_size` at 200
 * (auth-adjacent backend contract, unchanged here). The frontend used to
 * fetch a single page and discard `total`, so any site with >200 visible
 * defects (a real flight — Permian has 292 hotspots) silently showed only
 * the first 200. `useSiteDefectsQuery` (src/hooks/use-site-detail.ts) now
 * pages through the full result set.
 *
 * This seeds 250 defects (> the 200-per-page cap) so the mock's
 * `/api/v1/defects` route (fixtures/api-mocks.ts) must be hit twice
 * (page=1, page=2) for every one of them to be reachable.
 */

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

function buildManyDefects(count: number): MockDefect[] {
  return Array.from({ length: count }, (_, i) => ({
    id: `00000000-0000-0000-0000-${String(i).padStart(12, '0')}`,
    lng: 100 + (i % 20) * 0.001,
    lat: 100 + Math.floor(i / 20) * 0.001,
    severity: (i % 5) + 1,
  }));
}

test('all defects beyond the 200-per-page cap are reachable, and the total is shown', async ({
  page,
}) => {
  const defects = buildManyDefects(250);
  await installApiMocks(page, { defects });

  const defectRequests: Array<{ page: string | null; pageSize: string | null }> = [];
  page.on('request', (req) => {
    const url = new URL(req.url());
    // Only the SITE's defect pages. The nav asks the same endpoint for the
    // office review queue (`pending_field_assessment=true`), which is not the
    // pagination under test here.
    if (url.pathname === '/api/v1/defects' && url.searchParams.get('site_id') === TEST_SITE_ID) {
      defectRequests.push({
        page: url.searchParams.get('page'),
        pageSize: url.searchParams.get('page_size'),
      });
    }
  });

  await page.goto(`/sites/${TEST_SITE_ID}`);

  // The rail's count must reach the full 250 — not truncate at 200 — and
  // it must say so explicitly (never silently under-report again).
  await expect(page.getByTestId('defect-rail-count')).toContainText('250', {
    timeout: 15_000,
  });

  // No truncation warning: the safety cap (100 pages) was never hit.
  await expect(page.getByTestId('defect-truncated-warning')).toHaveCount(0);

  // The hook must have walked at least 2 pages (200 + 50) to reach all 250.
  await expect
    .poll(() => defectRequests.length, { timeout: 15_000 })
    .toBeGreaterThanOrEqual(2);
  const pageNumbers = defectRequests.map((r) => r.page).sort();
  expect(pageNumbers).toContain('1');
  expect(pageNumbers).toContain('2');
  // Every request respects the backend's page_size cap.
  for (const r of defectRequests) {
    expect(Number(r.pageSize)).toBeLessThanOrEqual(200);
  }
});

test('a site at or under the page-size cap needs only one request', async ({
  page,
}) => {
  const defects = buildManyDefects(50);
  await installApiMocks(page, { defects });

  const defectRequests: string[] = [];
  page.on('request', (req) => {
    const url = new URL(req.url());
    // Same scoping as above: the nav's review-queue poll is a different query.
    if (url.pathname === '/api/v1/defects' && url.searchParams.get('site_id') === TEST_SITE_ID) {
      defectRequests.push(req.url());
    }
  });

  await page.goto(`/sites/${TEST_SITE_ID}`);

  await expect(page.getByTestId('defect-rail-count')).toContainText('50', {
    timeout: 15_000,
  });
  await expect.poll(() => defectRequests.length, { timeout: 15_000 }).toBe(1);
});
