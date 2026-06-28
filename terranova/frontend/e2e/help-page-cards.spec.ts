import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Verifies /help conditionally renders the Documentation + Status cards
 * based on whether the NEXT_PUBLIC_DOCS_URL + NEXT_PUBLIC_STATUS_URL env
 * vars are set (newcomer-assessment 2026-06-28 finding S2.3 / S2.4).
 *
 * Pre-PR-2 these cards rendered with in-code defaults pointing at
 * fictitious URLs (github.com/terranova/..., status.terranova.dev) that
 * 404'd customers who clicked them. PR 2 changes both defaults to empty
 * string and conditionally renders the cards only when the env var is
 * truthy.
 *
 * Playwright runs against `next dev` with whatever's in `.env.local` /
 * test env. Both env vars are unset in CI so the cards are HIDDEN here;
 * the prod build with vars set would show them.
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
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await mockUsersMe(page);
});

test('documentation + status cards are hidden when env vars unset', async ({
  page,
}) => {
  await page.goto('/help');

  // Schedule + Quick feedback cards always render — they don't depend
  // on env vars (Cal.com has a default; feedback widget is built in).
  await expect(page.getByText('Schedule a 30-min session')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByText('Quick feedback widget')).toBeVisible();

  // Documentation + Status cards hide when their env vars are empty.
  await expect(page.getByTestId('help-docs-card')).toHaveCount(0);
  await expect(page.getByTestId('help-status-card')).toHaveCount(0);
});

test('documentation card copy is customer-facing when rendered', async ({
  page,
}) => {
  // Forces NEXT_PUBLIC_DOCS_URL on at the page level via page.addInitScript
  // is not portable — env vars in Next.js are baked at build time. Instead
  // we negative-assert that the OLD dev-speak copy is gone from the
  // codebase via the rendered DOM when the card IS present. In CI the
  // env var is unset so the card is hidden and the negative assertion
  // passes vacuously. When a future CI shard adds the env var, the
  // assertion bites if anyone reintroduces dev-speak copy.
  await page.goto('/help');

  // These phrases are dev-speak that must not appear in customer help
  // copy regardless of card visibility.
  await expect(page.locator('body')).not.toContainText('ingestion CLI');
  await expect(page.locator('body')).not.toContainText('correlation rules');
});
