import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Settings → "Assign to a sub-organization" (customer-org-hierarchy PR 8 +
 * subtree-aware move pickers): an admin moves a site or a user down into a
 * sub-org, up to the parent, or across to a sibling. Pickers are
 * subtree-scoped (GET /sites + GET /users?scope=subtree) and each item is
 * labeled with the org it currently lives in. Backend mocked.
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';
const SUB_ID = '00000000-0000-0000-0000-0000000000cc'; // Permian
const SUB2_ID = '00000000-0000-0000-0000-00000000dead'; // Sparta
const SITE_PARENT = '00000000-0000-0000-0000-0000000000dd'; // in the parent org
const SITE_SUB = '00000000-0000-0000-0000-00000000beef'; // in Permian
const TECH_PARENT = '00000000-0000-0000-0000-00000000ffff'; // in the parent org
const TECH_SUB = '00000000-0000-0000-0000-00000000cafe'; // in Permian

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

function site(id: string, orgId: string, name: string) {
  return {
    id, organization_id: orgId, name, vertical: 'solar',
    location_text: null, centroid: null, capacity_mw: null,
    commissioned_date: null, module_count: null, module_wp: null,
    nerc_cip_classification: null, settings: {},
    created_at: NOW, updated_at: NOW,
  };
}

function mockSites(page: Page, items: Array<Record<string, unknown>>) {
  return page.route(/\/api\/v1\/sites\?/, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items, total: items.length, page: 1, page_size: 50,
      }),
    }),
  );
}

// Query-safe: matches /api/v1/users and /api/v1/users?scope=subtree, but not
// /api/v1/users/me or /api/v1/users/{id}/move (those need a trailing segment,
// and their more-specific routes are registered after this one anyway).
function mockUsersList(page: Page, items: Array<Record<string, unknown>>) {
  return page.route(/\/api\/v1\/users(\?|$)/, (route: Route) =>
    route.fulfill({
      status: 200, contentType: 'application/json', body: JSON.stringify(items),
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

const PERMIAN = { id: SUB_ID, name: 'Permian', slug: 'permian', parent_org_id: ORG_ID };
const SPARTA = { id: SUB2_ID, name: 'Sparta', slug: 'sparta', parent_org_id: ORG_ID };

async function setup(
  page: Page,
  subOrgs: Array<Record<string, unknown>> = [PERMIAN, SPARTA],
) {
  await mockUsersList(page, [
    { id: TECH_PARENT, email: 'tech@test.dev', full_name: 'Tech Parent', role: 'field_tech', organization_id: ORG_ID },
    { id: TECH_SUB, email: 'sub@test.dev', full_name: 'Tech Sub', role: 'field_tech', organization_id: SUB_ID },
  ]);
  await mockUsersMe(page, 'admin');
  await mockOrgMe(page);
  await mockSubOrgs(page, subOrgs);
  await mockSites(page, [
    site(SITE_PARENT, ORG_ID, 'HQ Site'),
    site(SITE_SUB, SUB_ID, 'Mesa Array'),
  ]);
  await mockMoves(page);
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('admin moves a site down into a sub-org', async ({ page }) => {
  await setup(page);
  await page.goto('/settings');
  await expect(page.getByTestId('assign-suborg-card')).toBeVisible({
    timeout: 10_000,
  });

  await page.getByTestId('move-site-select').selectOption(SITE_PARENT);
  await page.getByTestId('move-site-target').selectOption(SUB_ID);
  const [req] = await Promise.all([
    page.waitForRequest(
      (r) => /\/sites\/.*\/move$/.test(r.url()) && r.method() === 'POST',
    ),
    page.getByTestId('move-site-submit').click(),
  ]);
  expect(req.url()).toContain(`/sites/${SITE_PARENT}/move`);
  expect(JSON.parse(req.postData() || '{}')).toMatchObject({
    organization_id: SUB_ID,
  });
});

test('site options are labeled with their current org', async ({ page }) => {
  await setup(page);
  await page.goto('/settings');
  await expect(page.getByTestId('assign-suborg-card')).toBeVisible({
    timeout: 10_000,
  });
  const options = page.locator('[data-testid="move-site-select"] option');
  await expect(options.filter({ hasText: 'HQ Site' })).toContainText('Orsted');
  await expect(options.filter({ hasText: 'Mesa Array' })).toContainText('Permian');
});

test('admin moves a sub-org site up to the parent', async ({ page }) => {
  await setup(page);
  await page.goto('/settings');
  await expect(page.getByTestId('assign-suborg-card')).toBeVisible({
    timeout: 10_000,
  });

  // Select the site that lives in Permian; its target list must offer the
  // parent (Orsted) and the sibling (Sparta) but NOT Permian itself.
  await page.getByTestId('move-site-select').selectOption(SITE_SUB);
  const targets = page.locator('[data-testid="move-site-target"] option');
  await expect(targets.filter({ hasText: 'Orsted (parent)' })).toHaveCount(1);
  await expect(targets.filter({ hasText: 'Sparta' })).toHaveCount(1);
  await expect(targets.filter({ hasText: 'Permian' })).toHaveCount(0);

  await page.getByTestId('move-site-target').selectOption(ORG_ID);
  const [req] = await Promise.all([
    page.waitForRequest(
      (r) => /\/sites\/.*\/move$/.test(r.url()) && r.method() === 'POST',
    ),
    page.getByTestId('move-site-submit').click(),
  ]);
  expect(req.url()).toContain(`/sites/${SITE_SUB}/move`);
  expect(JSON.parse(req.postData() || '{}')).toMatchObject({
    organization_id: ORG_ID,
  });
});

test('admin moves a user into a sub-org', async ({ page }) => {
  await setup(page);
  await page.goto('/settings');
  await expect(page.getByTestId('assign-suborg-card')).toBeVisible({
    timeout: 10_000,
  });

  await page.getByTestId('move-user-select').selectOption(TECH_PARENT);
  await page.getByTestId('move-user-target').selectOption(SUB_ID);
  const [req] = await Promise.all([
    page.waitForRequest(
      (r) => /\/users\/.*\/move$/.test(r.url()) && r.method() === 'POST',
    ),
    page.getByTestId('move-user-submit').click(),
  ]);
  expect(req.url()).toContain(`/users/${TECH_PARENT}/move`);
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
