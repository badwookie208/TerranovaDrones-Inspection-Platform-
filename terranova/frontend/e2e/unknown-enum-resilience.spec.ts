import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * A server-supplied enum value this build does not know must not take the page
 * down.
 *
 * The backend owns `document.kind` and `notification.kind` and deploys
 * independently of the frontend — the two services have sat as much as a week
 * apart in production. So "backend adds a kind, frontend has not shipped yet"
 * is a normal state, not a hypothetical.
 *
 * Both pages used to index a lookup table and dereference the result without
 * checking, so ONE unrecognised row white-screened the entire list with an
 * unhandled runtime error. Found by the mobile-overflow suite, which could not
 * render either page.
 */

const NOW = new Date().toISOString();

async function stubCommon(page: Page) {
  await page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: '00000000-0000-0000-0000-0000000000bb',
        email: 'admin@test.dev',
        full_name: 'Admin Tester',
        role: 'admin',
        is_platform_staff: false,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
  await page.route('**/api/v1/pilot/me', (route: Route) =>
    route.fulfill({ status: 401, contentType: 'application/json', body: '{}' }),
  );
  await page.route('**/api/v1/notifications/unread-count', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ unread_count: 1 }),
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await stubCommon(page);
});

test('an unknown document kind does not take down the documents page', async ({ page }) => {
  await page.route('**/api/v1/documents', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          {
            kind: 'report',
            title: 'A report the frontend understands',
            date: NOW,
            download_url: 'https://example.test/a.pdf',
            download_kind: 'object_url',
          },
          {
            // Shipped by a newer backend than this frontend.
            kind: 'commissioning_certificate',
            title: 'A kind this build has never heard of',
            date: NOW,
            download_url: 'https://example.test/b.pdf',
            download_kind: 'object_url',
          },
        ],
        total: 2,
      }),
    }),
  );

  await page.goto('/documents');

  // The page survives...
  await expect(page.getByTestId('documents-list')).toBeVisible();
  // ...the known row is unaffected...
  await expect(page.getByText('A report the frontend understands')).toBeVisible();
  // ...and the unknown one still shows rather than being dropped.
  await expect(page.getByText('A kind this build has never heard of')).toBeVisible();
});

test('an unknown notification kind does not take down the feed', async ({ page }) => {
  await page.route('**/api/v1/notifications**', (route: Route) => {
    if (route.request().url().includes('unread-count')) return route.fallback();
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          {
            kind: 'report_generated',
            target_id: '00000000-0000-0000-0000-0000000000c1',
            site_id: '00000000-0000-0000-0000-0000000000a1',
            site_name: 'Permian Block 087',
            description: 'A notification the frontend understands',
            read: false,
            timestamp: NOW,
          },
          {
            kind: 'warranty_claim_filed',
            target_id: '00000000-0000-0000-0000-0000000000c2',
            site_id: '00000000-0000-0000-0000-0000000000a1',
            site_name: 'Permian Block 087',
            description: 'A kind this build has never heard of',
            read: false,
            timestamp: NOW,
          },
        ],
        unread_count: 2,
        read_at: null,
        limit: 50,
        offset: 0,
      }),
    });
  });

  await page.goto('/notifications');

  await expect(page.getByText('A notification the frontend understands')).toBeVisible();
  await expect(page.getByText('A kind this build has never heard of')).toBeVisible();
});
