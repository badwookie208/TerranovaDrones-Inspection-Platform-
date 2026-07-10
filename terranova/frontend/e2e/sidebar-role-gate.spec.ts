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

function mockUsersMe(
  page: Page,
  role: 'admin' | 'viewer' | 'analyst' | 'field_tech',
  isStaff: boolean = false,
) {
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
        is_platform_staff: isStaff,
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
  // The sidebar checks /pilot/me to decide whether to show the Pilot-portal
  // link. Default: this account is NOT a pilot (401), so the link is hidden.
  // Pilot-specific tests override this route before navigating.
  await page.route('**/api/v1/pilot/me', (route) =>
    route.fulfill({
      status: 401,
      contentType: 'application/json',
      body: JSON.stringify({ error: { code: 'UNAUTHORIZED', message: 'no' } }),
    }),
  );
}

/** A pilot profile from GET /pilot/me — has an `id`, which the gate requires. */
function mockPilotMe(page: Page) {
  return page.route('**/api/v1/pilot/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000f1',
        name: 'Pat Pilot',
        email: 'admin@test.dev',
        credential_level: 'part107_ir_insured',
        certifications: ['ITC-L1'],
        accepts_substation: false,
        status: 'active',
      }),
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

test('platform staff sees the cross-org Quotes nav entry', async ({ page }) => {
  await mockUsersMe(page, 'admin', true);
  await page.goto('/dashboard');

  // The staff-only "Quotes" entry (/admin/quotes). /Quotes/ is case-sensitive
  // so it matches "Quotes" but not the customer "My quotes" entry.
  await expect(page.getByRole('link', { name: /Quotes/ })).toBeVisible();
});

test('non-staff admin does NOT see the cross-org Quotes nav entry', async ({
  page,
}) => {
  // Regression: /admin/quotes is require_staff, so a customer-org admin must
  // not see it (it would 403 on click). Gated on is_platform_staff, not role.
  await mockUsersMe(page, 'admin', false);
  await page.goto('/dashboard');

  await expect(page.getByRole('link', { name: /Dashboard/ })).toBeVisible();
  await expect(page.getByRole('link', { name: /Quotes/ })).toHaveCount(0);
});

test('viewer does NOT see the Quotes nav entry', async ({ page }) => {
  await mockUsersMe(page, 'viewer');
  await page.goto('/dashboard');

  await expect(page.getByRole('link', { name: /Dashboard/ })).toBeVisible();
  await expect(page.getByRole('link', { name: /Quotes/ })).toHaveCount(0);
});

test('an account that is ALSO a pilot sees the Pilot portal nav link', async ({
  page,
}) => {
  await mockUsersMe(page, 'admin');
  await mockPilotMe(page); // /pilot/me returns a pilot profile → link shows
  await page.goto('/dashboard');

  const link = page.getByTestId('nav-pilot-portal');
  await expect(link).toBeVisible();
  await expect(link).toHaveAttribute('href', '/pilots');
});

test('a non-pilot account does NOT see the Pilot portal nav link', async ({
  page,
}) => {
  // Default stub: /pilot/me → 401, so the gate keeps the link hidden.
  await mockUsersMe(page, 'admin');
  await page.goto('/dashboard');

  await expect(page.getByRole('link', { name: /Dashboard/ })).toBeVisible();
  await expect(page.getByTestId('nav-pilot-portal')).toHaveCount(0);
});
