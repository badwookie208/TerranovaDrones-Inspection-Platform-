import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Settings "Team" card (team-management PR 2): an admin sees a member list +
 * invite form; a viewer doesn't see the card at all. Invite POSTs
 * /users/invite; deactivate PATCHes /users/{id}.
 */

const NOW = new Date().toISOString();
const ME_ID = '00000000-0000-0000-0000-0000000000ee';
const MATE_ID = '00000000-0000-0000-0000-0000000000f0';

function member(
  id: string,
  role: string,
  email: string,
  is_active = true,
) {
  return {
    id,
    organization_id: '00000000-0000-0000-0000-0000000000bb',
    email,
    full_name: null,
    role,
    is_active,
    is_platform_staff: false,
    weekly_digest_opt_in: true,
    created_at: NOW,
    updated_at: NOW,
  };
}

// One handler for every /users* call, dispatched by method + path (avoids a
// glob accidentally shadowing /users/me — `?` is a wildcard in Playwright
// globs, and `**/users` vs `**/users/*` precedence is fiddly).
async function mockUsers(
  page: Page,
  meRole: 'admin' | 'viewer',
  onWrite: (kind: 'invite' | 'patch') => void = () => {},
) {
  await page.route('**/api/v1/users**', (route: Route) => {
    const url = route.request().url();
    const method = route.request().method();
    if (url.includes('/users/me')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(member(ME_ID, meRole, `${meRole}@test.dev`)),
      });
    }
    if (url.endsWith('/users/invite') && method === 'POST') {
      onWrite('invite');
      return route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify({
          user: member('00000000-0000-0000-0000-0000000000f9', 'viewer', 'new@x.dev'),
          invited: false,
          invite_error: null,
        }),
      });
    }
    if (method === 'PATCH') {
      onWrite('patch');
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(member(MATE_ID, 'viewer', 'mate@test.dev', false)),
      });
    }
    // GET list (own org).
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([
        member(ME_ID, meRole, `${meRole}@test.dev`),
        member(MATE_ID, 'viewer', 'mate@test.dev'),
      ]),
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

test('admin sees the Team card with members and an invite form', async ({
  page,
}) => {
  await mockUsers(page, 'admin');
  await page.goto('/settings');

  await expect(page.getByTestId('invite-form')).toBeVisible();
  const list = page.getByTestId('team-list');
  await expect(list).toBeVisible();
  // The teammate's email appears in the row (name + sub-line) — first() is enough.
  await expect(list.getByText('mate@test.dev').first()).toBeVisible();
});

test('viewer does not see the Team card', async ({ page }) => {
  await mockUsers(page, 'viewer');
  await page.goto('/settings');

  // Account card confirms the page rendered.
  await expect(page.getByText('Signed-in email')).toBeVisible();
  await expect(page.getByTestId('invite-form')).toHaveCount(0);
  await expect(page.getByTestId('team-list')).toHaveCount(0);
});

test('inviting a teammate POSTs /users/invite', async ({ page }) => {
  let invited = false;
  await mockUsers(page, 'admin', (kind) => {
    if (kind === 'invite') invited = true;
  });
  await page.goto('/settings');

  await page.getByTestId('invite-form').getByLabel('Email').fill('new@x.dev');
  await page.getByRole('button', { name: 'Invite' }).click();

  await expect.poll(() => invited).toBe(true);
});

test('deactivating a member PATCHes /users/{id}', async ({ page }) => {
  let patched = false;
  await mockUsers(page, 'admin', (kind) => {
    if (kind === 'patch') patched = true;
  });
  await page.goto('/settings');

  await page.getByRole('button', { name: 'Deactivate' }).click();
  await expect.poll(() => patched).toBe(true);
});
