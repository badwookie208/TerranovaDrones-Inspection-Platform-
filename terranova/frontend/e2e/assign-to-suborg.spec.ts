import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Settings → "Assign to a sub-organization" (customer-org-hierarchy PR 8):
 * an admin moves a site or a user into a sub-org. Backend mocked.
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';
const SUB_ID = '00000000-0000-0000-0000-0000000000cc';
const SITE_ID = '00000000-0000-0000-0000-0000000000dd';
const OTHER_USER_ID = '00000000-0000-0000-0000-00000000ffff';

function mockOrgMe(page: Page) {
  return page.route('**/api/v1/organizations/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: ORG_ID, name: 'Orsted', slug: 'orsted', logo_url: null,
        parent_org_id: null, settings: {}, created_at: NOW, updated_at: NOW,
      }),
    }),
  );
}

function mockSubOrgs(page: Page, list: Array<Record<string, unknown>>) {
  return page.route('**/api/v1/organizations/*/sub-orgs', (route: Route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    return route.fulfill({
      status: 200, contentType: 'application/json', body: JSON.stringify(list),
    });
  });
}

function mockSites(page: Page) {
  return page.route(/\/api\/v1\/sites\?/, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [{
          id: SITE_ID, organization_id: ORG_ID, name: 'Permian Site',
          vertical: 'solar', location_text: null, centroid: null,
          capacity_mw: null, commissioned_date: null, module_count: null,
          module_wp: null, nerc_cip_classification: null, settings: {},
          created_at: NOW, updated_at: NOW,
        }],
        total: 1, page: 1, page_size: 50,
      }),
    }),
  );
}

function mockUsersList(page: Page) {
  return page.route('**/api/v1/users', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([{
        id: OTHER_USER_ID, email: 'tech@test.dev', full_name: 'Tech Person',
        role: 'field_tech', organization_id: ORG_ID,
      }]),
    }),
  );
}

function mockUsersMe(page: Page, role: string = 'admin') {
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: ORG_ID, email: 'admin@test.dev', full_name: 'Admin',
        role, created_at: NOW, updated_at: NOW,
      }),
    }),
  );
}

function mockMoves(page: Page) {
  page.route('**/api/v1/sites/*/move', (route: Route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: '{}' }),
  );
  return page.route('**/api/v1/users/*/move', (route: Route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: '{}' }),
  );
}

async function setup(page: Page, subOrgs: Array<Record<string, unknown>>) {
  await mockUsersList(page);
  await mockUsersMe(page, 'admin');
  await mockOrgMe(page);
  await mockSubOrgs(page, subOrgs);
  await mockSites(page);
  await mockMoves(page);
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

const PERMIAN = { id: SUB_ID, name: 'Permian', slug: 'permian', parent_org_id: ORG_ID };

test('admin moves a site into a sub-org', async ({ page }) => {
  await setup(page, [PERMIAN]);
  await page.goto('/settings');
  await expect(page.getByTestId('assign-suborg-card')).toBeVisible({
    timeout: 10_000,
  });

  await page.getByTestId('move-site-select').selectOption(SITE_ID);
  await page.getByTestId('move-site-target').selectOption(SUB_ID);
  const [req] = await Promise.all([
    page.waitForRequest(
      (r) => /\/sites\/.*\/move$/.test(r.url()) && r.method() === 'POST',
    ),
    page.getByTestId('move-site-submit').click(),
  ]);
  expect(req.url()).toContain(`/sites/${SITE_ID}/move`);
  expect(JSON.parse(req.postData() || '{}')).toMatchObject({
    organization_id: SUB_ID,
  });
});

test('admin moves a user into a sub-org', async ({ page }) => {
  await setup(page, [PERMIAN]);
  await page.goto('/settings');
  await expect(page.getByTestId('assign-suborg-card')).toBeVisible({
    timeout: 10_000,
  });

  await page.getByTestId('move-user-select').selectOption(OTHER_USER_ID);
  await page.getByTestId('move-user-target').selectOption(SUB_ID);
  const [req] = await Promise.all([
    page.waitForRequest(
      (r) => /\/users\/.*\/move$/.test(r.url()) && r.method() === 'POST',
    ),
    page.getByTestId('move-user-submit').click(),
  ]);
  expect(req.url()).toContain(`/users/${OTHER_USER_ID}/move`);
  expect(JSON.parse(req.postData() || '{}')).toMatchObject({
    organization_id: SUB_ID,
  });
});

test('card is hidden when there are no sub-orgs', async ({ page }) => {
  await setup(page, []);
  await page.goto('/settings');
  // The settings page still renders; the assign card does not.
  await expect(page.getByTestId('org-structure-card')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('assign-suborg-card')).toHaveCount(0);
});
