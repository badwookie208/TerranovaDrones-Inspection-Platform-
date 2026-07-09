import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Settings → "Organization structure" card (customer-org-hierarchy PR 4c).
 * An org admin sees the sub-org tree and can create a sub-org; the create
 * form is hidden from non-admins. Backend is mocked per-test via page.route
 * (Playwright runs against `next dev`, no live API).
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

function mockUsersMe(page: Page, role: string = 'admin') {
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: ORG_ID,
        email: 'admin@test.dev',
        full_name: 'Admin',
        role,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

function mockOrgMe(page: Page) {
  return page.route('**/api/v1/organizations/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: ORG_ID,
        name: 'Orsted',
        slug: 'orsted',
        logo_url: null,
        parent_org_id: null,
        settings: {},
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

function mockSubOrgs(page: Page, store: Array<Record<string, unknown>>) {
  return page.route(
    `**/api/v1/organizations/${ORG_ID}/sub-orgs`,
    (route: Route) => {
      const req = route.request();
      if (req.method() === 'POST') {
        const body = JSON.parse(req.postData() || '{}');
        const created = {
          id: `sub-${store.length + 1}`,
          name: body.name,
          slug: body.slug,
          parent_org_id: ORG_ID,
          logo_url: null,
          settings: {},
          created_at: NOW,
          updated_at: NOW,
        };
        store.push(created);
        return route.fulfill({
          status: 201,
          contentType: 'application/json',
          body: JSON.stringify(created),
        });
      }
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(store),
      });
    },
  );
}

test('admin sees the org-structure card and creates a sub-org', async ({
  page,
}) => {
  const store: Array<Record<string, unknown>> = [];
  await mockUsersMe(page, 'admin');
  await mockOrgMe(page);
  await mockSubOrgs(page, store);

  await page.goto('/settings');
  await expect(page.getByTestId('org-structure-card')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('sub-org-empty')).toBeVisible();

  await page.getByTestId('sub-org-name-input').fill('Permian');
  const [req] = await Promise.all([
    page.waitForRequest(
      (r) =>
        r.url().endsWith(`/organizations/${ORG_ID}/sub-orgs`) &&
        r.method() === 'POST',
    ),
    page.getByTestId('create-sub-org-form').getByRole('button').click(),
  ]);
  // The name is sent verbatim and the slug is derived client-side.
  expect(JSON.parse(req.postData() || '{}')).toMatchObject({
    name: 'Permian',
    slug: 'permian',
  });

  // React Query invalidates + refetches the list → the new sub-org appears.
  await expect(page.getByTestId('sub-org-list')).toContainText('Permian');
});

test('non-admin does not see the create form', async ({ page }) => {
  const store: Array<Record<string, unknown>> = [];
  await mockUsersMe(page, 'viewer');
  await mockOrgMe(page);
  await mockSubOrgs(page, store);

  await page.goto('/settings');
  await expect(page.getByTestId('org-structure-card')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('create-sub-org-form')).toHaveCount(0);
});
