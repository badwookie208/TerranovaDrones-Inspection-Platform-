import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Browser verification for role-gated sidebar nav entries.
 *
 * The /audit nav link is admin-only (the underlying endpoint is admin-
 * only too — see audit_log.py). A viewer who saw the link and clicked
 * it would get a 403 panel, which the strategic-direction memo's "fresh-
 * hire UX bar" calls out as exactly the kind of jarring rough edge we
 * want to avoid. Hide rather than 403-on-click.
 */

const NOW = new Date().toISOString();

function mockUsersMe(page: Page, role: 'admin' | 'viewer' | 'analyst' | 'field_tech') {
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: '00000000-0000-0000-0000-0000000000bb',
        email: `${role}@test.dev`,
        full_name: role,
        role,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

// Stub everything else the sidebar/page might hit so the dashboard
// renders without console noise.
async function stubAuthenticatedPage(page: Page) {
  await page.route('**/api/v1/sites**', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 50 }),
    }),
  );
  await page.route('**/api/v1/dashboard**', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({}),
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await stubAuthenticatedPage(page);
});

test('admin sees the Audit log nav entry', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await page.goto('/dashboard');

  const auditLink = page.getByRole('link', { name: /Audit log/ });
  await expect(auditLink).toBeVisible();
});

test('viewer does NOT see the Audit log nav entry', async ({ page }) => {
  await mockUsersMe(page, 'viewer');
  await page.goto('/dashboard');

  // Wait until the sidebar's other entries are mounted so we know
  // /users/me has resolved before asserting the audit link is absent.
  await expect(page.getByRole('link', { name: /Dashboard/ })).toBeVisible();

  const auditLink = page.getByRole('link', { name: /Audit log/ });
  await expect(auditLink).toHaveCount(0);
});

test('analyst does NOT see the Audit log nav entry', async ({ page }) => {
  await mockUsersMe(page, 'analyst');
  await page.goto('/dashboard');

  await expect(page.getByRole('link', { name: /Dashboard/ })).toBeVisible();
  await expect(page.getByRole('link', { name: /Audit log/ })).toHaveCount(0);
});

test('admin sees the Quotes nav entry', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await page.goto('/dashboard');

  await expect(page.getByRole('link', { name: /Quotes/ })).toBeVisible();
});

test('viewer does NOT see the Quotes nav entry', async ({ page }) => {
  await mockUsersMe(page, 'viewer');
  await page.goto('/dashboard');

  await expect(page.getByRole('link', { name: /Dashboard/ })).toBeVisible();
  await expect(page.getByRole('link', { name: /Quotes/ })).toHaveCount(0);
});
