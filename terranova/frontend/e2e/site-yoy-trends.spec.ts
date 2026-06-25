import { test, expect, type Page, type Route } from '@playwright/test';

import { installApiMocks, TEST_SITE_ID } from './fixtures/api-mocks';
import { signInAsDevUser } from './fixtures/auth';

/**
 * Browser verification for the YoY trend tab on /sites/[id] (G5 PR β).
 * Mocks GET /api/v1/sites/{id}/yoy per-test so no live backend is required.
 *
 * The catch-all from installApiMocks would 404 the /yoy path; each test
 * registers a more-specific route LATER so it wins by reverse-registration
 * precedence.
 */

const NOW = new Date();
const ONE_YEAR_AGO = new Date(NOW.getTime() - 365 * 24 * 60 * 60 * 1000);
const TWO_YEARS_AGO = new Date(NOW.getTime() - 730 * 24 * 60 * 60 * 1000);
const SIX_MONTHS_AGO = new Date(NOW.getTime() - 180 * 24 * 60 * 60 * 1000);

interface YoyPoint {
  inspection_id: string;
  inspection_date: string;
  defect_count: number;
  critical_count: number;
  estimated_annual_loss_usd: number;
  severity_mix?: Record<string, number>;
}

interface YoyResponse {
  site_id: string;
  site_name: string;
  inspections: YoyPoint[];
  delta: {
    defect_count_change: number;
    defect_count_pct_change: number | null;
    estimated_annual_loss_change_usd: number;
    estimated_annual_loss_pct_change: number | null;
    critical_count_change: number;
  } | null;
}

function mkPoint(overrides: Partial<YoyPoint>): YoyPoint {
  return {
    inspection_id: '00000000-0000-0000-0000-000000000000',
    inspection_date: NOW.toISOString(),
    defect_count: 0,
    critical_count: 0,
    estimated_annual_loss_usd: 0,
    severity_mix: { '1': 0, '2': 0, '3': 0, '4': 0, '5': 0 },
    ...overrides,
  };
}

function mockYoy(page: Page, body: YoyResponse | { status: number }) {
  return page.route(`**/api/v1/sites/${TEST_SITE_ID}/yoy`, (route: Route) => {
    if ('status' in body) {
      return route.fulfill({
        status: body.status,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'mock' }),
      });
    }
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(body),
    });
  });
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  // The site-detail page also fetches /sites, /sites/{id}, /defects,
  // /inspections — installApiMocks stubs those defaults.
  await installApiMocks(page, { defects: [] });
});

test('renders delta cards + sparkline + history table at 3+ inspections', async ({ page }) => {
  await mockYoy(page, {
    site_id: TEST_SITE_ID,
    site_name: 'Test Solar Site',
    inspections: [
      mkPoint({
        inspection_id: 'i-1',
        inspection_date: TWO_YEARS_AGO.toISOString(),
        defect_count: 2,
        critical_count: 1,
        estimated_annual_loss_usd: 300,
      }),
      mkPoint({
        inspection_id: 'i-2',
        inspection_date: ONE_YEAR_AGO.toISOString(),
        defect_count: 5,
        critical_count: 3,
        estimated_annual_loss_usd: 4200,
      }),
      mkPoint({
        inspection_id: 'i-3',
        inspection_date: SIX_MONTHS_AGO.toISOString(),
        defect_count: 3,
        critical_count: 2,
        estimated_annual_loss_usd: 3000,
      }),
    ],
    delta: {
      defect_count_change: -2,
      defect_count_pct_change: -40,
      estimated_annual_loss_change_usd: -1200,
      estimated_annual_loss_pct_change: -28.6,
      critical_count_change: -1,
    },
  });

  await page.goto(`/sites/${TEST_SITE_ID}`);

  const trendsTab = page.getByRole('button', { name: /Trends/ });
  await expect(trendsTab).toBeVisible({ timeout: 10_000 });
  await trendsTab.click();

  await expect(page.getByTestId('yoy-panel')).toBeVisible();
  await expect(page.getByTestId('yoy-delta-card-defects')).toContainText('-2');
  await expect(page.getByTestId('yoy-delta-card-defects')).toContainText('40.0%');
  await expect(page.getByTestId('yoy-delta-card-annual-loss')).toContainText('$1,200');
  await expect(page.getByTestId('yoy-sparkline')).toBeVisible();
  // 3 history rows.
  await expect(
    page.getByTestId('yoy-history-table').locator('tbody tr'),
  ).toHaveCount(3);
});

test('shows delta cards + sparkline placeholder at exactly 2 inspections', async ({ page }) => {
  await mockYoy(page, {
    site_id: TEST_SITE_ID,
    site_name: 'Test Solar Site',
    inspections: [
      mkPoint({
        inspection_id: 'i-1',
        inspection_date: ONE_YEAR_AGO.toISOString(),
        defect_count: 1,
        estimated_annual_loss_usd: 100,
      }),
      mkPoint({
        inspection_id: 'i-2',
        inspection_date: NOW.toISOString(),
        defect_count: 4,
        critical_count: 1,
        estimated_annual_loss_usd: 800,
      }),
    ],
    delta: {
      defect_count_change: 3,
      defect_count_pct_change: 300,
      estimated_annual_loss_change_usd: 700,
      estimated_annual_loss_pct_change: 700,
      critical_count_change: 1,
    },
  });

  await page.goto(`/sites/${TEST_SITE_ID}`);
  await page.getByRole('button', { name: /Trends/ }).click();

  await expect(page.getByTestId('yoy-panel')).toBeVisible();
  await expect(page.getByTestId('yoy-delta-card-defects')).toContainText('+3');
  // 2 points → sparkline shows the placeholder, not the SVG.
  await expect(page.getByTestId('yoy-sparkline-placeholder')).toBeVisible();
  await expect(page.getByTestId('yoy-sparkline')).toHaveCount(0);
  await expect(
    page.getByTestId('yoy-history-table').locator('tbody tr'),
  ).toHaveCount(2);
});

test('renders first-inspection state when site has exactly 1 inspection', async ({ page }) => {
  await mockYoy(page, {
    site_id: TEST_SITE_ID,
    site_name: 'Test Solar Site',
    inspections: [
      mkPoint({
        inspection_id: 'i-1',
        inspection_date: NOW.toISOString(),
        defect_count: 7,
        critical_count: 2,
        estimated_annual_loss_usd: 1500,
      }),
    ],
    delta: null,
  });

  await page.goto(`/sites/${TEST_SITE_ID}`);
  await page.getByRole('button', { name: /Trends/ }).click();

  await expect(page.getByTestId('yoy-first-inspection')).toBeVisible();
  await expect(page.getByText(/First inspection at this site/)).toBeVisible();
  await expect(page.getByTestId('yoy-panel')).toHaveCount(0);
});

test('renders empty state when site has no processed inspections', async ({ page }) => {
  await mockYoy(page, {
    site_id: TEST_SITE_ID,
    site_name: 'Test Solar Site',
    inspections: [],
    delta: null,
  });

  await page.goto(`/sites/${TEST_SITE_ID}`);
  await page.getByRole('button', { name: /Trends/ }).click();

  await expect(page.getByTestId('yoy-empty')).toBeVisible();
});

test('renders error state when the YoY endpoint fails', async ({ page }) => {
  await mockYoy(page, { status: 500 });

  await page.goto(`/sites/${TEST_SITE_ID}`);
  await page.getByRole('button', { name: /Trends/ }).click();

  await expect(page.getByTestId('yoy-error')).toBeVisible();
});

test('Trends tab is a peer of Map + Correlation', async ({ page }) => {
  await mockYoy(page, {
    site_id: TEST_SITE_ID,
    site_name: 'Test Solar Site',
    inspections: [],
    delta: null,
  });

  await page.goto(`/sites/${TEST_SITE_ID}`);

  // All three tabs are visible.
  await expect(page.getByRole('button', { name: /Map/ })).toBeVisible();
  await expect(page.getByRole('button', { name: /Correlation/ })).toBeVisible();
  await expect(page.getByRole('button', { name: /Trends/ })).toBeVisible();
});
