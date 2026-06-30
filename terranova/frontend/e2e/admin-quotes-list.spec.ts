import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

// Tests for /admin/quotes (Quote arc PR δ) — list view + status filter +
// row click navigation + PDF download per row + role gating + empty state.

const NOW = new Date().toISOString();
const IN_TEN_DAYS = new Date(Date.now() + 10 * 86_400_000).toISOString();
const IN_THREE_DAYS = new Date(Date.now() + 3 * 86_400_000).toISOString();

function mockUsersMe(page: Page, role: 'admin' | 'viewer') {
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

function stubSidebarDependencies(page: Page) {
  return Promise.all([
    page.route('**/api/v1/sites**', (route: Route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [], total: 0 }) }),
    ),
    page.route('**/api/v1/dashboard**', (route: Route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({}) }),
    ),
  ]);
}

function quote(overrides: Record<string, unknown> = {}) {
  return {
    id: 1,
    created_at: NOW,
    updated_at: NOW,
    created_by: null,
    customer_name: 'Acme Solar',
    customer_email: 'a@acme.com',
    customer_company: null,
    customer_location: 'Midland, TX',
    vertical: 'solar',
    inputs: { vertical: 'solar' },
    tier_base_amount_usd: '1700.00',
    total_amount_usd: '1700.00',
    status: 'draft',
    expires_at: IN_TEN_DAYS,
    pdf_s3_key: null,
    notes: null,
    line_items: [],
    ...overrides,
  };
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await stubSidebarDependencies(page);
});

test('list view renders rows from the API', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await page.route('**/api/v1/quotes**', (route: Route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          quote({ id: 11, customer_name: 'Acme Solar', total_amount_usd: '1700.00' }),
          quote({ id: 12, customer_name: 'Sunset Power', vertical: 'substation', total_amount_usd: '12400.00', status: 'sent' }),
        ],
        total: 2,
      }),
    });
  });

  await page.goto('/admin/quotes');
  await expect(page.getByTestId('quotes-table')).toBeVisible();
  await expect(page.getByText('Acme Solar')).toBeVisible();
  await expect(page.getByText('Sunset Power')).toBeVisible();
  await expect(page.getByText('$12,400.00')).toBeVisible();
});

test('status filter sends ?status= query', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  const captured: string[] = [];
  await page.route('**/api/v1/quotes**', (route: Route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    captured.push(route.request().url());
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0 }),
    });
  });

  await page.goto('/admin/quotes');
  await expect(page.getByTestId('status-filter')).toBeVisible();
  await page.getByTestId('status-filter').selectOption('sent');
  await page.waitForTimeout(200);
  // First request had no status; second request includes status=sent.
  expect(captured.some((u) => u.includes('status=sent'))).toBe(true);
});

test('row click navigates to detail page', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await page.route('**/api/v1/quotes**', (route: Route) => {
    const url = route.request().url();
    if (url.includes('/quotes/11')) {
      return route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify(quote({ id: 11 })),
      });
    }
    if (route.request().method() !== 'GET') return route.fallback();
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [quote({ id: 11 })], total: 1 }),
    });
  });

  await page.goto('/admin/quotes');
  await page.getByTestId('quotes-row').first().click();
  await page.waitForURL('**/admin/quotes/11');
});

test('PDF download icon stops row-click propagation', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  let pdfRequested = false;
  let navigated = false;

  await page.route('**/api/v1/quotes**', (route: Route) => {
    const url = route.request().url();
    if (url.endsWith('/quotes/11/pdf')) {
      pdfRequested = true;
      return route.fulfill({
        status: 200, contentType: 'application/pdf', body: Buffer.from('%PDF-FAKE'),
      });
    }
    if (url.includes('/quotes/11') && !url.endsWith('/pdf')) {
      navigated = true;
      return route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify(quote({ id: 11 })),
      });
    }
    return route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ items: [quote({ id: 11 })], total: 1 }),
    });
  });

  await page.goto('/admin/quotes');
  await page.getByTestId('row-download-pdf').first().click();
  await page.waitForTimeout(300);
  expect(pdfRequested).toBe(true);
  expect(navigated).toBe(false); // stopPropagation worked — no detail-page request
});

test('viewer sees the forbidden panel', async ({ page }) => {
  await mockUsersMe(page, 'viewer');
  await page.route('**/api/v1/quotes**', (route: Route) =>
    route.fulfill({
      status: 403,
      contentType: 'application/json',
      body: JSON.stringify({ error: { code: 'forbidden', message: 'admin required', details: null } }),
    }),
  );

  await page.goto('/admin/quotes');
  await expect(page.getByTestId('quotes-forbidden')).toBeVisible();
});

test('empty state with status filter shows context-appropriate copy', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await page.route('**/api/v1/quotes**', (route: Route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    return route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0 }),
    });
  });

  await page.goto('/admin/quotes');
  // No-status empty state shows the CTA
  await expect(page.getByText(/Create the first quote/)).toBeVisible();
  await page.getByTestId('status-filter').selectOption('accepted');
  await expect(page.getByText(/No quotes with status "accepted"/)).toBeVisible();
});

test('row near expiry shows the Soon badge; not for expired status', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await page.route('**/api/v1/quotes**', (route: Route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    return route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({
        items: [
          quote({ id: 21, customer_name: 'Soon', expires_at: IN_THREE_DAYS, status: 'sent' }),
          quote({ id: 22, customer_name: 'Already-expired', expires_at: IN_THREE_DAYS, status: 'expired' }),
        ],
        total: 2,
      }),
    });
  });

  await page.goto('/admin/quotes');
  const badges = page.getByTestId('expiring-soon');
  await expect(badges).toHaveCount(1); // only the 'sent' row shows Soon
});
