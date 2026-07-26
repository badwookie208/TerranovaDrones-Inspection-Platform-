import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Browser verification for the customer-side /substations surface
 * (G1.γ.2 of the substation SaaS arc).
 *
 * Mocks GET /api/v1/sites?vertical=substation + GET /api/v1/defects
 * + GET /api/v1/users/me per-test so no live backend is required.
 * The role-gate logic itself lives on the backend (G1.γ.1) — these
 * tests verify the frontend renders what the backend hands back.
 */

const NOW = new Date().toISOString();

function mockUsersMeAsAdmin(page: Page) {
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: '00000000-0000-0000-0000-0000000000bb',
        email: 'admin@test.dev',
        full_name: 'Admin',
        role: 'admin',
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

function mkSubstation(
  id: string,
  name: string,
  nerc_cip: string | null,
  location = 'Permian Basin, TX',
) {
  return {
    id,
    organization_id: '00000000-0000-0000-0000-0000000000bb',
    name,
    vertical: 'substation',
    location_text: location,
    centroid: null,
    capacity_mw: null,
    commissioned_date: null,
    module_count: null,
    module_wp: null,
    nerc_cip_classification: nerc_cip,
    settings: {},
    created_at: NOW,
    updated_at: NOW,
  };
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await mockUsersMeAsAdmin(page);
});

test('list page renders substations with NERC CIP badges', async ({ page }) => {
  await page.route('**/api/v1/sites?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          mkSubstation('11111111-1111-1111-1111-111111111111', 'Acme Substation Bay 4', 'public'),
          mkSubstation('22222222-2222-2222-2222-222222222222', 'Riverside Substation', 'BCSI'),
          mkSubstation('33333333-3333-3333-3333-333333333333', 'Old Switchyard', null),
        ],
        total: 3,
        page: 1,
        page_size: 200,
      }),
    }),
  );

  await page.goto('/substations');

  await expect(page.getByRole('heading', { name: 'Substations' })).toBeVisible();
  await expect(page.locator('tbody tr')).toHaveCount(3);
  await expect(page.getByText('Acme Substation Bay 4')).toBeVisible();
  await expect(page.getByText('public', { exact: true })).toBeVisible();
  await expect(page.getByText('BCSI', { exact: true })).toBeVisible();
  await expect(page.getByText('3 of 3')).toBeVisible();
});

test('list filter narrows by name', async ({ page }) => {
  await page.route('**/api/v1/sites?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          mkSubstation('11111111-1111-1111-1111-111111111111', 'Acme Bay 4', 'public'),
          mkSubstation('22222222-2222-2222-2222-222222222222', 'Riverside Sub', 'BCSI'),
        ],
        total: 2,
        page: 1,
        page_size: 200,
      }),
    }),
  );

  await page.goto('/substations');
  await expect(page.locator('tbody tr')).toHaveCount(2);

  await page.getByPlaceholder(/filter by name/i).fill('riverside');
  await expect(page.locator('tbody tr')).toHaveCount(1);
  await expect(page.getByText('1 of 2')).toBeVisible();
});

test('empty state renders when org has no substations', async ({ page }) => {
  await page.route('**/api/v1/sites?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 200 }),
    }),
  );

  await page.goto('/substations');
  await expect(page.getByText('No substations yet.')).toBeVisible();
});

test('detail page renders defects sorted by severity descending', async ({ page }) => {
  const siteId = '11111111-1111-1111-1111-111111111111';
  await page.route(`**/api/v1/sites/${siteId}`, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(mkSubstation(siteId, 'Acme Substation', 'public')),
    }),
  );
  await page.route('**/api/v1/defects?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          {
            id: 'd1', inspection_id: 'i1', asset_id: 'a1',
            defect_type_id: 't1', severity: 3, status: 'new',
            nerc_cip_classification: 'public', delta_temp_c: 12.5,
            confidence: 0.7, recommended_action: 'Check connection',
            notes: null, source_detection_id: null,
            created_at: NOW, updated_at: NOW,
          },
          {
            id: 'd2', inspection_id: 'i1', asset_id: 'a1',
            defect_type_id: 't1', severity: 5, status: 'new',
            nerc_cip_classification: 'public', delta_temp_c: 42.0,
            confidence: 0.95, recommended_action: 'Emergency shutdown',
            notes: null, source_detection_id: null,
            created_at: NOW, updated_at: NOW,
          },
        ],
        total: 2,
        page: 1,
        page_size: 200,
      }),
    }),
  );

  await page.goto(`/substations/${siteId}`);

  await expect(page.getByRole('heading', { name: 'Acme Substation' })).toBeVisible();
  // 2 visible defects.
  await expect(page.getByText(/2 defects visible/i)).toBeVisible();
  // CRIT comes before MED in the table (sorted by severity desc).
  const severityCells = page.locator('tbody tr td:first-child');
  await expect(severityCells.nth(0)).toContainText('CRIT');
  await expect(severityCells.nth(1)).toContainText('MED');
});

test('detail page loads ALL defects across pages (no silent 200-cap)', async ({ page }) => {
  const siteId = '11111111-1111-1111-1111-111111111111';
  await page.route(`**/api/v1/sites/${siteId}`, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(mkSubstation(siteId, 'Big Substation', 'public')),
    }),
  );

  const TOTAL = 260; // > the 200 page cap
  const all = Array.from({ length: TOTAL }, (_, i) => ({
    id: `d${i}`, inspection_id: 'i1', asset_id: 'a1', defect_type_id: 't1',
    severity: 3, status: 'new', nerc_cip_classification: 'public',
    delta_temp_c: 10, confidence: 0.5, recommended_action: null, notes: null,
    source_detection_id: null, created_at: NOW, updated_at: NOW,
  }));
  const requestedPages: number[] = [];
  await page.route('**/api/v1/defects?**', (route: Route) => {
    const url = new URL(route.request().url());
    const p = Number(url.searchParams.get('page') ?? '1');
    const size = Number(url.searchParams.get('page_size') ?? '200');
    requestedPages.push(p);
    const start = (p - 1) * size;
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: all.slice(start, start + size),
        total: TOTAL,
        page: p,
        page_size: size,
      }),
    });
  });

  await page.goto(`/substations/${siteId}`);

  // All 260 surface — NOT silently capped at 200.
  await expect(page.getByText(/260 defects visible/i)).toBeVisible();
  // Proves the hook paginated (regression guard: a single-page fetch never
  // requests page 2, so this fails if the 200-cap is reintroduced).
  expect(requestedPages).toContain(2);
});

test('detail empty defects state renders with friendly copy', async ({ page }) => {
  const siteId = '11111111-1111-1111-1111-111111111111';
  await page.route(`**/api/v1/sites/${siteId}`, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(mkSubstation(siteId, 'Empty Substation', 'public')),
    }),
  );
  await page.route('**/api/v1/defects?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 200 }),
    }),
  );

  await page.goto(`/substations/${siteId}`);
  await expect(page.getByText('No defects to show.')).toBeVisible();
});

test('sidebar shows the Substations nav entry', async ({ page }) => {
  await page.route('**/api/v1/sites?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 200 }),
    }),
  );

  await page.goto('/substations');
  const link = page.getByRole('link', { name: /^Substations$/ });
  await expect(link).toBeVisible();
});
