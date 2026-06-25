import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Browser verification for the customer-side /field/substations/[id]
 * surface (G1.ε of the substation SaaS arc).
 *
 * Mocks /api/v1/sites/{id} + /api/v1/assets + /api/v1/defects + /api/v1/users/me
 * per-test so no live backend is required. Backend role-gating itself
 * (G1.γ.1) is verified by the backend test suite; these tests verify
 * the frontend renders correctly given the backend's response.
 */

const NOW = new Date().toISOString();
const SITE_ID = '11111111-1111-1111-1111-111111111111';
const BAY_A = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa';
const BAY_B = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb';
const BAY_C = 'cccccccc-cccc-cccc-cccc-cccccccccccc';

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

function mkSite() {
  return {
    id: SITE_ID,
    organization_id: '00000000-0000-0000-0000-0000000000bb',
    name: 'Acme Substation',
    vertical: 'substation',
    location_text: 'Reeves County, TX',
    centroid: null,
    capacity_mw: null,
    commissioned_date: null,
    module_count: null,
    module_wp: null,
    nerc_cip_classification: 'public',
    settings: {},
    created_at: NOW,
    updated_at: NOW,
  };
}

function mkBay(id: string, ext: string) {
  return {
    id,
    site_id: SITE_ID,
    parent_id: null,
    external_id: ext,
    asset_type: 'bay',
    name: ext,
    metadata: {},
    created_at: NOW,
    updated_at: NOW,
  };
}

function mkDefect(
  id: string,
  bayId: string,
  severity: number,
  extras: Partial<Record<string, unknown>> = {},
) {
  return {
    id,
    inspection_id: 'i1',
    asset_id: bayId,
    defect_type_id: 't1',
    severity,
    status: 'new',
    nerc_cip_classification: 'public',
    delta_temp_c: 30 + severity,
    confidence: 0.8,
    recommended_action: null,
    notes: null,
    source_detection_id: null,
    created_at: NOW,
    updated_at: NOW,
    ...extras,
  };
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await mockUsersMeAsAdmin(page);
  await page.route(`**/api/v1/sites/${SITE_ID}`, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(mkSite()),
    }),
  );
});

test('bay queue sorts by max-severity desc; CRIT bays first', async ({ page }) => {
  await page.route('**/api/v1/assets?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          mkBay(BAY_A, 'Bay 01 / 138kV'),
          mkBay(BAY_B, 'Bay 02 / 138kV'),
          mkBay(BAY_C, 'Bay 03 / 138kV'),
        ],
        total: 3, page: 1, page_size: 200,
      }),
    }),
  );
  await page.route('**/api/v1/defects?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          // Bay A has a MED (3), Bay B has a CRIT (5), Bay C has no defects.
          mkDefect('d1', BAY_A, 3),
          mkDefect('d2', BAY_B, 5),
          mkDefect('d3', BAY_B, 2),
        ],
        total: 3, page: 1, page_size: 200,
      }),
    }),
  );

  await page.goto(`/field/substations/${SITE_ID}`);

  // Bay B (CRIT) should be first, Bay A (MED) second, Bay C (none) last.
  const queueButtons = page.locator('aside[aria-label="Bay queue"] button');
  await expect(queueButtons.nth(0)).toContainText('Bay 02 / 138kV');
  await expect(queueButtons.nth(0)).toContainText('CRIT');
  await expect(queueButtons.nth(1)).toContainText('Bay 01 / 138kV');
  await expect(queueButtons.nth(1)).toContainText('MED');
  await expect(queueButtons.nth(2)).toContainText('Bay 03 / 138kV');
  await expect(queueButtons.nth(2)).toContainText('No defects');
});

test('first bay auto-selected; right panel shows that bay\'s defects', async ({ page }) => {
  await page.route('**/api/v1/assets?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [mkBay(BAY_A, 'Bay 01'), mkBay(BAY_B, 'Bay 02')],
        total: 2, page: 1, page_size: 200,
      }),
    }),
  );
  await page.route('**/api/v1/defects?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          mkDefect('d-crit', BAY_A, 5, { recommended_action: 'Emergency shutdown' }),
          mkDefect('d-med', BAY_B, 3),
        ],
        total: 2, page: 1, page_size: 200,
      }),
    }),
  );

  await page.goto(`/field/substations/${SITE_ID}`);

  // Bay A is highest-severity (CRIT) so it should auto-select.
  await expect(page.getByRole('heading', { name: 'Bay 01' })).toBeVisible();
  await expect(page.getByText('Emergency shutdown')).toBeVisible();
  // Bay B's defect should NOT be visible (it's selected to Bay A's panel).
  await expect(page.locator('section').getByText('1 defect visible')).toBeVisible();
});

test('clicking a bay swaps the right panel', async ({ page }) => {
  await page.route('**/api/v1/assets?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [mkBay(BAY_A, 'Bay 01'), mkBay(BAY_B, 'Bay 02')],
        total: 2, page: 1, page_size: 200,
      }),
    }),
  );
  await page.route('**/api/v1/defects?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          mkDefect('d-a', BAY_A, 5, { recommended_action: 'Fix A' }),
          mkDefect('d-b', BAY_B, 3, { recommended_action: 'Fix B' }),
        ],
        total: 2, page: 1, page_size: 200,
      }),
    }),
  );

  await page.goto(`/field/substations/${SITE_ID}`);
  await expect(page.getByText('Fix A')).toBeVisible();

  await page.getByRole('button', { name: /Bay 02/ }).click();
  await expect(page.getByText('Fix B')).toBeVisible();
  await expect(page.getByText('Fix A')).not.toBeVisible();
});

test('empty bay queue copy guides operator', async ({ page }) => {
  await page.route('**/api/v1/assets?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 200 }),
    }),
  );
  await page.route('**/api/v1/defects?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 200 }),
    }),
  );

  await page.goto(`/field/substations/${SITE_ID}`);
  await expect(page.getByText(/No bays scaffolded/)).toBeVisible();
});

test('bay with no defects shows the no-defects-to-action copy', async ({ page }) => {
  await page.route('**/api/v1/assets?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [mkBay(BAY_A, 'Bay 01')],
        total: 1, page: 1, page_size: 200,
      }),
    }),
  );
  await page.route('**/api/v1/defects?**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 200 }),
    }),
  );

  await page.goto(`/field/substations/${SITE_ID}`);
  await expect(page.getByText('No defects to action on this bay.')).toBeVisible();
});
