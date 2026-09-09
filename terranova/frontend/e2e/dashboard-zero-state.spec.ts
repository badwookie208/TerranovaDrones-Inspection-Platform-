import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Verifies the /dashboard zero-state rendering when total_sites === 0
 * (newcomer-assessment 2026-06-28 finding S1.3). Pre-PR-2 the panel
 * rendered "No sites need attention right now" + four zero-KPIs for a brand-
 * new customer — false reassurance. PR 2 adds a third state branch
 * (zero-sites) distinct from "empty-because-all-clean" (which only
 * applies when total_sites > 0 + needs_attention is empty).
 *
 * Playwright runs against `next dev`, so process.env.NODE_ENV is
 * 'development' and the dev-facing copy renders for negative-assertion
 * tests (matching sites-empty-error.spec.ts pattern).
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';

const PROD_ZERO_SITES_COPY =
  "Your inspection coordinator hasn't onboarded sites for your account yet.";
const PROD_RECENT_ACTIVITY_COPY =
  'Activity will appear here as your inspection coordinator processes flights for your portfolio.';
const KPI_BANNER_COPY =
  'Setup in progress — your inspection coordinator will start populating these once your portfolio is onboarded.';

function mockUsersMe(page: Page) {
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: ORG_ID,
        email: 'admin@test.dev',
        full_name: 'Admin',
        role: 'admin',
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

function mockDashboardPortfolio(page: Page, payload: object) {
  return page.route('**/api/v1/dashboard/portfolio**', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(payload),
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await mockUsersMe(page);
});

test('zero-sites account shows welcome zero-state, not all-clean reassurance', async ({
  page,
}) => {
  await mockDashboardPortfolio(page, {
    total_sites: 0,
    total_annual_loss_usd: 0,
    open_critical_defects: 0,
    inspections_last_30_days: 0,
    needs_attention: [],
    recent_activity: [],
    since: NOW,
  });

  await page.goto('/dashboard');
  await expect(page.getByTestId('dashboard-zero-sites')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('dashboard-zero-sites')).toContainText(
    'Welcome to Terranova',
  );
  // The all-clean copy MUST NOT render in this state.
  await expect(page.locator('body')).not.toContainText(
    'No sites need attention right now',
  );
});

test('zero-sites account shows KPI banner above the four-zero grid', async ({
  page,
}) => {
  await mockDashboardPortfolio(page, {
    total_sites: 0,
    total_annual_loss_usd: 0,
    open_critical_defects: 0,
    inspections_last_30_days: 0,
    needs_attention: [],
    recent_activity: [],
    since: NOW,
  });

  await page.goto('/dashboard');
  await expect(page.getByTestId('kpi-zero-sites-banner')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('kpi-zero-sites-banner')).toContainText(
    KPI_BANNER_COPY,
  );
});

test('zero-sites account shows zero-state copy in recent-activity feed', async ({
  page,
}) => {
  await mockDashboardPortfolio(page, {
    total_sites: 0,
    total_annual_loss_usd: 0,
    open_critical_defects: 0,
    inspections_last_30_days: 0,
    needs_attention: [],
    recent_activity: [],
    since: NOW,
  });

  await page.goto('/dashboard');
  await expect(page.getByTestId('recent-activity-zero-sites')).toBeVisible({
    timeout: 10_000,
  });
});

test('all-clean state (total_sites > 0, empty defects) preserves old copy', async ({
  page,
}) => {
  // Regression guard: when an account has sites but no current defects,
  // the all-clean copy must still render. This is the genuine all-clear
  // state — distinct from zero-sites.
  //
  // ⚠️ The wording changed on 2026-09-09. It used to read "All sites in good
  // condition", which asserted a fact about the SITES; the backend's
  // inclusion test ignored `open_critical_count`, so a site with open
  // criticals and no cost estimate rendered exactly this message. The copy
  // now describes the LIST, which is the only thing the query establishes.
  await mockDashboardPortfolio(page, {
    total_sites: 5,
    total_annual_loss_usd: 0,
    open_critical_defects: 0,
    inspections_last_30_days: 2,
    needs_attention: [],
    recent_activity: [],
    since: NOW,
  });

  await page.goto('/dashboard');
  await expect(page.locator('body')).toContainText(
    'No sites need attention right now',
    { timeout: 10_000 },
  );
  // ⛔ And the claim it replaced must not come back.
  await expect(page.locator('body')).not.toContainText(
    'All sites in good condition',
  );
  // KPI banner MUST NOT render when total_sites > 0.
  await expect(page.getByTestId('kpi-zero-sites-banner')).toHaveCount(0);
  // Zero-sites empty-state MUST NOT render.
  await expect(page.getByTestId('dashboard-zero-sites')).toHaveCount(0);
});

test('prod-facing zero-state copy is NOT shown under next dev', async ({
  page,
}) => {
  // Mirror of sites-empty-error.spec.ts's negative assertion pattern.
  // Playwright runs under NODE_ENV=development so the dev variant of the
  // zero-state copy renders, NOT the customer-facing prod variant.
  await mockDashboardPortfolio(page, {
    total_sites: 0,
    total_annual_loss_usd: 0,
    open_critical_defects: 0,
    inspections_last_30_days: 0,
    needs_attention: [],
    recent_activity: [],
    since: NOW,
  });

  await page.goto('/dashboard');
  await expect(page.getByTestId('dashboard-zero-sites')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByTestId('dashboard-zero-sites')).not.toContainText(
    PROD_ZERO_SITES_COPY,
  );
  await expect(page.getByTestId('recent-activity-zero-sites')).not.toContainText(
    PROD_RECENT_ACTIVITY_COPY,
  );
});

test('commissioning acceptance KPI renders with the grade breakdown', async ({
  page,
}) => {
  await mockUsersMe(page);
  await mockDashboardPortfolio(page, {
    total_sites: 3,
    total_annual_loss_usd: 1000,
    open_critical_defects: 1,
    inspections_last_30_days: 2,
    needs_attention: [],
    recent_activity: [],
    acceptance: { total: 2, passed: 1, conditional: 0, failed: 1 },
    since: NOW,
  });

  await page.goto('/dashboard');
  const kpi = page.getByTestId('acceptance-kpi');
  await expect(kpi).toBeVisible({ timeout: 10_000 });
  await expect(kpi).toContainText('IEC 62446-1');
  await expect(kpi).toContainText('1 Pass');
  await expect(kpi).toContainText('1 Fail');
});

test('acceptance KPI is hidden when there are no commissioning flights', async ({
  page,
}) => {
  await mockUsersMe(page);
  await mockDashboardPortfolio(page, {
    total_sites: 3,
    total_annual_loss_usd: 1000,
    open_critical_defects: 1,
    inspections_last_30_days: 2,
    needs_attention: [],
    recent_activity: [],
    acceptance: { total: 0, passed: 0, conditional: 0, failed: 0 },
    since: NOW,
  });

  await page.goto('/dashboard');
  await expect(page.getByText('Sites monitored')).toBeVisible({ timeout: 10_000 });
  await expect(page.getByTestId('acceptance-kpi')).toHaveCount(0);
});
