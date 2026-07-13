import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Documents hub (documents-hub PR 2): a unified list of every downloadable
 * customer PDF with a type filter and per-row download. Reports open a stored
 * object-store URL in a new tab; invoices/quotes/punch-lists bearer-blob-fetch
 * a render-on-demand /api route.
 */

const NOW = new Date().toISOString();

function mockMe(page: Page) {
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: '00000000-0000-0000-0000-0000000000bb',
        email: 'viewer@test.dev',
        full_name: 'Viewer',
        role: 'viewer',
        is_platform_staff: false,
        weekly_digest_opt_in: true,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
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
}

const DOCS = {
  items: [
    {
      kind: 'report',
      title: 'Inspection report v2',
      date: NOW,
      site_id: '00000000-0000-0000-0000-0000000000a1',
      site_name: 'Permian A',
      inspection_id: '00000000-0000-0000-0000-0000000000c1',
      status: null,
      version: 2,
      // An already-public http URL (in prod reports are s3:// resolved via
      // NEXT_PUBLIC_S3_PUBLIC_URL; toPublicUrl passes http(s) through as-is, so
      // the test doesn't depend on that env var being set).
      download_url: 'https://cdn.example.com/reports/r1.pdf',
      download_kind: 'object_url',
    },
    {
      kind: 'invoice',
      title: 'Invoice INV-00001',
      date: NOW,
      site_id: null,
      site_name: null,
      inspection_id: null,
      status: 'sent',
      version: null,
      download_url: '/api/v1/invoices/mine/1/pdf',
      download_kind: 'api_pdf',
    },
    {
      kind: 'punch_list',
      title: 'EPC punch list',
      date: NOW,
      site_id: '00000000-0000-0000-0000-0000000000a1',
      site_name: 'Permian A',
      inspection_id: '00000000-0000-0000-0000-0000000000c1',
      status: null,
      version: null,
      download_url: '/api/v1/inspections/00000000-0000-0000-0000-0000000000c1/punch-list.pdf',
      download_kind: 'api_pdf',
    },
  ],
  total: 3,
};

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await mockMe(page);
  await stubChrome(page);
  await page.route('**/api/v1/documents', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(DOCS),
    }),
  );
});

test('lists every document type and filters by kind', async ({ page }) => {
  await page.goto('/documents');

  await expect(page.getByText('Inspection report v2')).toBeVisible();
  await expect(page.getByText('Invoice INV-00001')).toBeVisible();
  await expect(page.getByText('EPC punch list')).toBeVisible();

  // Filter to Reports only.
  await page.getByRole('tab', { name: 'Reports' }).click();
  await expect(page.getByText('Inspection report v2')).toBeVisible();
  await expect(page.getByText('Invoice INV-00001')).toHaveCount(0);
  await expect(page.getByText('EPC punch list')).toHaveCount(0);
});

test('shows the version for documents that have one', async ({ page }) => {
  await page.goto('/documents');
  // The report is v2; the metadata line reads "Report · v2 · Permian A · …".
  // The title "Inspection report v2" has no middot, so "· v2" is unique to the
  // metadata badge.
  await expect(page.getByText(/· v2/).first()).toBeVisible();
});

test('search filters by title and by site name', async ({ page }) => {
  await page.goto('/documents');
  await expect(page.getByTestId('documents-list')).toBeVisible();

  const search = page.getByTestId('documents-search');

  // By title — only the invoice matches "invoice".
  await search.fill('invoice');
  await expect(page.getByText('Invoice INV-00001')).toBeVisible();
  await expect(page.getByText('Inspection report v2')).toHaveCount(0);
  await expect(page.getByText('EPC punch list')).toHaveCount(0);

  // By site name — both Permian A docs match; the invoice (no site) drops.
  await search.fill('permian');
  await expect(page.getByText('Inspection report v2')).toBeVisible();
  await expect(page.getByText('EPC punch list')).toBeVisible();
  await expect(page.getByText('Invoice INV-00001')).toHaveCount(0);

  // Clearing the search restores the full list.
  await search.fill('');
  await expect(page.getByText('Invoice INV-00001')).toBeVisible();
});

test('an api_pdf document bearer-fetches its render-on-demand route', async ({
  page,
}) => {
  let hitPdf = false;
  await page.route('**/api/v1/invoices/mine/1/pdf', (route) => {
    hitPdf = true;
    return route.fulfill({
      status: 200,
      contentType: 'application/pdf',
      body: '%PDF-1.4 fake',
    });
  });

  await page.goto('/documents');
  await page
    .getByRole('button', { name: 'Download Invoice INV-00001' })
    .click();

  await expect.poll(() => hitPdf).toBe(true);
});

test('a report (object_url) opens the resolved public URL in a new tab', async ({
  page,
  context,
}) => {
  // A report navigates the new tab straight to its object-store URL (no bearer
  // blob fetch). Assert the object-store host is requested — context.route also
  // covers the popup. (Asserting on the loaded popup is flaky: a PDF response
  // doesn't fire a reliable load state.)
  let openedReport = false;
  await context.route('**/cdn.example.com/**', (route) => {
    openedReport = true;
    return route.fulfill({
      status: 200,
      contentType: 'application/pdf',
      body: '%PDF-1.4 fake',
    });
  });

  await page.goto('/documents');
  await page
    .getByRole('button', { name: 'Download Inspection report v2' })
    .click();

  await expect.poll(() => openedReport).toBe(true);
});
