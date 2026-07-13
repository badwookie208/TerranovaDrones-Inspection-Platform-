import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Browser verification for the customer notifications hub (PR 2).
 *
 * Covers: the feed page renders the three event kinds with read/unread
 * styling, the sidebar shows an unread badge, "Mark all read" bumps the
 * watermark (feed + badge refetch to zero), and the empty state.
 */

const NOW = new Date().toISOString();

function mockUsersMe(page: Page) {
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
        is_platform_staff: false,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

// Stub the other routes the sidebar/page touch so nothing hangs on the network.
async function stubChrome(page: Page) {
  await page.route('**/api/v1/pilot/me', (route) =>
    route.fulfill({ status: 401, contentType: 'application/json', body: '{}' }),
  );
  await page.route('**/api/v1/sites**', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 50 }),
    }),
  );
}

const UNREAD_FEED = {
  items: [
    {
      kind: 'critical_defect_detected',
      timestamp: NOW,
      site_id: '00000000-0000-0000-0000-0000000000a1',
      site_name: 'Permian A',
      target_id: '00000000-0000-0000-0000-0000000000d1',
      description: 'Severity 5 defect detected',
      read: false,
    },
    {
      kind: 'inspection_completed',
      timestamp: NOW,
      site_id: '00000000-0000-0000-0000-0000000000a1',
      site_name: 'Permian A',
      target_id: '00000000-0000-0000-0000-0000000000i1',
      description: 'Inspection completed',
      read: false,
    },
    {
      kind: 'report_generated',
      timestamp: NOW,
      site_id: '00000000-0000-0000-0000-0000000000a1',
      site_name: 'Permian A',
      target_id: '00000000-0000-0000-0000-0000000000r1',
      description: 'Report v1 generated',
      read: true,
    },
  ],
  unread_count: 2,
  read_at: null,
  limit: 30,
  offset: 0,
};

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await mockUsersMe(page);
  await stubChrome(page);
});

test('renders the feed and shows an unread badge in the sidebar', async ({
  page,
}) => {
  await page.route('**/api/v1/notifications/unread-count', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ unread_count: 2 }),
    }),
  );
  await page.route('**/api/v1/notifications?*', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(UNREAD_FEED),
    }),
  );

  await page.goto('/notifications');

  await expect(
    page.getByText('Severity 5 defect detected'),
  ).toBeVisible();
  await expect(page.getByText('Inspection completed')).toBeVisible();
  await expect(page.getByText('Report v1 generated')).toBeVisible();

  const badge = page.getByTestId('nav-notifications-badge');
  await expect(badge).toHaveText('2');
});

test('"Mark all read" bumps the watermark and clears the unread state', async ({
  page,
}) => {
  let marked = false;

  await page.route('**/api/v1/notifications/unread-count', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ unread_count: marked ? 0 : 2 }),
    }),
  );
  await page.route('**/api/v1/notifications?*', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(
        marked
          ? {
              ...UNREAD_FEED,
              items: UNREAD_FEED.items.map((i) => ({ ...i, read: true })),
              unread_count: 0,
              read_at: NOW,
            }
          : UNREAD_FEED,
      ),
    }),
  );
  await page.route('**/api/v1/notifications/mark-read', (route) => {
    marked = true;
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ read_at: NOW }),
    });
  });

  await page.goto('/notifications');

  const markButton = page.getByRole('button', { name: /Mark all read/ });
  await expect(markButton).toBeEnabled();
  await markButton.click();

  // Badge disappears (unread → 0) and the button becomes disabled.
  await expect(page.getByTestId('nav-notifications-badge')).toHaveCount(0);
  await expect(markButton).toBeDisabled();
});

test('empty state when there are no notifications', async ({ page }) => {
  await page.route('**/api/v1/notifications/unread-count', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ unread_count: 0 }),
    }),
  );
  await page.route('**/api/v1/notifications?*', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [],
        unread_count: 0,
        read_at: null,
        limit: 30,
        offset: 0,
      }),
    }),
  );

  await page.goto('/notifications');

  await expect(page.getByText(/all caught up|No notifications yet/)).toBeVisible();
  await expect(page.getByTestId('notifications-list')).toHaveCount(0);
  await expect(page.getByTestId('nav-notifications-badge')).toHaveCount(0);
  await expect(page.getByRole('button', { name: /Mark all read/ })).toBeDisabled();
});

function feedItem(kind: string, n: number, read = true) {
  return {
    kind,
    timestamp: NOW,
    site_id: '00000000-0000-0000-0000-0000000000a1',
    site_name: 'Permian A',
    target_id: `t-${n}`,
    description: `Event ${n} (${kind})`,
    read,
  };
}

test('kind filter narrows the feed to one type', async ({ page }) => {
  await page.route('**/api/v1/notifications/unread-count', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ unread_count: 2 }),
    }),
  );
  await page.route('**/api/v1/notifications?*', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(UNREAD_FEED),
    }),
  );

  await page.goto('/notifications');
  await expect(page.getByText('Severity 5 defect detected')).toBeVisible();
  await expect(page.getByText('Inspection completed')).toBeVisible();

  // Filter to critical defects only — the other two kinds drop out.
  await page
    .getByTestId('notification-filter-critical_defect_detected')
    .click();
  await expect(page.getByText('Severity 5 defect detected')).toBeVisible();
  await expect(page.getByText('Inspection completed')).toHaveCount(0);
  await expect(page.getByText('Report v1 generated')).toHaveCount(0);

  // Back to "All" restores the full feed.
  await page.getByTestId('notification-filter-all').click();
  await expect(page.getByText('Inspection completed')).toBeVisible();
});

test('Load more fetches the next page, then disappears', async ({ page }) => {
  await page.route('**/api/v1/notifications/unread-count', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ unread_count: 0 }),
    }),
  );
  // Page 0 returns a full page (30) → there IS a next page. Page 30 returns a
  // short page (2) → the feed ends and "Load more" goes away.
  await page.route('**/api/v1/notifications?*', (route) => {
    const offset = Number(
      new URL(route.request().url()).searchParams.get('offset') ?? '0',
    );
    const items =
      offset === 0
        ? Array.from({ length: 30 }, (_, i) =>
            feedItem('inspection_completed', i),
          )
        : [
            feedItem('inspection_completed', 100),
            feedItem('inspection_completed', 101),
          ];
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items,
        unread_count: 0,
        read_at: NOW,
        limit: 30,
        offset,
      }),
    });
  });

  await page.goto('/notifications');
  await expect(
    page.getByText('Event 0 (inspection_completed)'),
  ).toBeVisible();

  const loadMore = page.getByTestId('notifications-load-more');
  await expect(loadMore).toBeVisible();
  // Second-page item not present until we load it.
  await expect(
    page.getByText('Event 100 (inspection_completed)'),
  ).toHaveCount(0);

  await loadMore.click();

  await expect(
    page.getByText('Event 100 (inspection_completed)'),
  ).toBeVisible();
  // Short second page → no more pages → button gone.
  await expect(loadMore).toHaveCount(0);
});
