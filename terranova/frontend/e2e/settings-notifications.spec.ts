import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Browser verification for the weekly-digest opt-out toggle on /settings (PR 3).
 *
 * The digest email only goes to org admins, so the toggle is admin-only. It
 * reads/writes the caller's own `weekly_digest_opt_in` via PATCH /users/me.
 */

const NOW = new Date().toISOString();

function meBody(
  role: 'admin' | 'viewer',
  weeklyDigestOptIn: boolean,
) {
  return {
    id: '00000000-0000-0000-0000-0000000000ee',
    organization_id: '00000000-0000-0000-0000-0000000000bb',
    email: `${role}@test.dev`,
    full_name: role,
    role,
    is_platform_staff: false,
    weekly_digest_opt_in: weeklyDigestOptIn,
    created_at: NOW,
    updated_at: NOW,
  };
}

// Stateful /users/me: GET returns the current opt-in; PATCH mutates it.
// (No list stub — a `users?*` / `users**` glob would also match `/users/me`
// because `?` is a wildcard in Playwright globs, shadowing this route.)
async function mockMe(page: Page, role: 'admin' | 'viewer') {
  let optIn = true;
  await page.route('**/api/v1/users/me', (route: Route) => {
    if (route.request().method() === 'PATCH') {
      const body = route.request().postDataJSON() as {
        weekly_digest_opt_in?: boolean;
      };
      if (typeof body.weekly_digest_opt_in === 'boolean') {
        optIn = body.weekly_digest_opt_in;
      }
    }
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(meBody(role, optIn)),
    });
  });
}

async function stubChrome(page: Page) {
  await page.route('**/api/v1/pilot/me', (route) =>
    route.fulfill({ status: 401, contentType: 'application/json', body: '{}' }),
  );
  await page.route('**/api/v1/notifications/unread-count', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ unread_count: 0 }),
    }),
  );
  // Sub-orgs endpoint returns an ARRAY — an empty one keeps OrgStructureCard's
  // list happy and makes AssignToSubOrgCard render nothing (no sub-orgs), so
  // neither settings card crashes the page.
  await page.route('**/api/v1/organizations/*/sub-orgs', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: '[]' }),
  );
  await page.route('**/api/v1/organizations/me', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000bb',
        name: 'Test Org',
        slug: 'test-org',
        logo_url: null,
        settings: {},
      }),
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await stubChrome(page);
});

test('admin can toggle the weekly digest email off', async ({ page }) => {
  await mockMe(page, 'admin');
  await page.goto('/settings');

  const toggle = page.getByTestId('weekly-digest-toggle');
  await expect(toggle).toBeVisible();
  await expect(toggle).toHaveAttribute('aria-checked', 'true');

  await toggle.click();

  // After the PATCH + current-user invalidation, the refetch reflects opt-out.
  await expect(toggle).toHaveAttribute('aria-checked', 'false');
});

test('viewer does not see the weekly-digest toggle', async ({ page }) => {
  await mockMe(page, 'viewer');
  await page.goto('/settings');

  // The Account card always renders — wait for it so we know the page settled.
  await expect(page.getByText('Signed-in email')).toBeVisible();
  await expect(page.getByTestId('weekly-digest-toggle')).toHaveCount(0);
});
