import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * "Field proposes, office confirms" — the office side (#863's web half).
 *
 * A technician flagged a finding from the phone; the office sees it in the
 * Field flags queue and on the defect page, and answers with Confirm or
 * Reject. Backend mocked. Routes are scoped by RegExp, never by glob
 * wildcards (see reference-frontend-e2e-playwright: `?` changed meaning
 * between Playwright versions).
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';
const FLAGGED_ID = '00000000-0000-0000-0000-0000000000d1';
const REVISIT_ID = '00000000-0000-0000-0000-0000000000d2';

function mockUsersMe(
  page: Page,
  role: 'admin' | 'analyst' | 'viewer',
  staff = false,
) {
  return page.route(/\/api\/v1\/users\/me$/, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: ORG_ID,
        email: `${role}@test.dev`,
        full_name: role,
        role,
        is_platform_staff: staff,
        weekly_digest_opt_in: false,
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

function defect(
  id: string,
  overrides: Partial<Record<string, unknown>> = {},
) {
  return {
    id,
    inspection_id: '00000000-0000-0000-0000-0000000000c1',
    asset_id: null,
    defect_type_id: '00000000-0000-0000-0000-0000000000a1',
    severity: 3,
    status: 'new',
    location: null,
    delta_temp_c: 6.1,
    affected_module_count: 1,
    thermal_image_url: null,
    rgb_image_url: null,
    estimated_power_loss_kw: null,
    estimated_annual_loss_usd: null,
    confidence: null,
    recommended_action: 'Inspect module',
    notes: null,
    correlation_notes: [],
    acknowledged_at: null,
    acknowledged_by: null,
    resolved_at: null,
    field_assessment: 'not_a_defect',
    field_assessment_by: '00000000-0000-0000-0000-0000000000f1',
    field_assessment_at: NOW,
    field_assessment_reason: 'ground glint, not a module',
    field_assessment_review: null,
    field_assessment_reviewed_by: null,
    field_assessment_reviewed_at: null,
    dismissed_by: null,
    dismissed_at: null,
    visible_to_customer: true,
    created_at: NOW,
    updated_at: NOW,
    ...overrides,
  };
}

const QUEUE = [
  defect(FLAGGED_ID),
  defect(REVISIT_ID, {
    field_assessment: 'needs_revisit',
    field_assessment_reason: 'array was de-energised',
    severity: 4,
  }),
];

async function mockQueue(page: Page, items = QUEUE) {
  await page.route(/\/api\/v1\/defects\?.*pending_field_assessment=true/, (route: Route) => {
    // The nav asks for page_size=1 (a count), the page for 200 (the list):
    // honour the page size the way the backend would, keep `total` whole.
    const url = new URL(route.request().url());
    const size = Number(url.searchParams.get('page_size') ?? '200');
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: items.slice(0, size), total: items.length, page: 1, page_size: size }),
    });
  });
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('an analyst sees the queue, and Confirm sends the review with no status of its own', async ({ page }) => {
  await mockUsersMe(page, 'analyst');
  await mockQueue(page);
  const patches: unknown[] = [];
  await page.route(/\/api\/v1\/defects\/[^/?]+$/, (route: Route) => {
    if (route.request().method() === 'PATCH') {
      patches.push(JSON.parse(route.request().postData() || '{}'));
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(
          defect(FLAGGED_ID, { status: 'dismissed', field_assessment_review: 'confirmed' }),
        ),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(defect(FLAGGED_ID)) });
  });

  await page.goto('/field-flags');
  await expect(page.getByTestId('field-flags-count')).toContainText('2 flags waiting', {
    timeout: 10_000,
  });
  const rows = page.getByTestId('field-flag-row');
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toContainText('Not a defect');
  await expect(rows.nth(0)).toContainText('ground glint, not a module');
  // The consequence is spelled out before the click.
  await expect(rows.nth(0).getByTestId('field-flag-confirm')).toContainText('dismissed');
  await expect(rows.nth(1).getByTestId('field-flag-confirm')).toContainText('work ordered');

  await rows.nth(0).getByTestId('field-flag-confirm').click();
  await expect.poll(() => patches.length).toBe(1);
  expect(patches[0]).toEqual({ field_assessment_review: 'confirmed' });
});

test('the nav shows how many flags are waiting — the only notification a flag gets', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await mockQueue(page);
  await page.goto('/dashboard');
  await expect(page.getByTestId('nav-field-flags-badge')).toHaveText('2', { timeout: 10_000 });
});

test('the defect page shows the flag and Reject leaves the status alone', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await mockQueue(page);
  await page.route(/\/api\/v1\/defects\/[^/]+\/asset-path$/, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ defect_id: FLAGGED_ID, crumbs: [] }),
    }),
  );
  const patches: unknown[] = [];
  await page.route(/\/api\/v1\/defects\/[^/?]+$/, (route: Route) => {
    if (route.request().method() === 'PATCH') {
      patches.push(JSON.parse(route.request().postData() || '{}'));
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(defect(FLAGGED_ID, { field_assessment_review: 'rejected' })),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(defect(FLAGGED_ID)) });
  });

  await page.goto(`/defects/${FLAGGED_ID}`);
  const card = page.getByTestId('field-assessment-card');
  await expect(card).toBeVisible({ timeout: 10_000 });
  await expect(card).toHaveAttribute('data-state', 'pending');
  await expect(card).toContainText('Not a defect');
  await expect(card).toContainText('ground glint, not a module');

  await card.getByTestId('field-assessment-reject').click();
  await expect.poll(() => patches.length).toBe(1);
  expect(patches[0]).toEqual({ field_assessment_review: 'rejected' });
});

test("the server's 409 sentence reaches the screen instead of a generic failure", async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await mockQueue(page);
  await page.route(/\/api\/v1\/defects\/[^/?]+$/, (route: Route) => {
    if (route.request().method() === 'PATCH') {
      return route.fulfill({
        status: 409,
        contentType: 'application/json',
        body: JSON.stringify({
          error: {
            code: 'CONFLICT',
            message: 'This assessment has already been reviewed as rejected; clear the review first if it must change.',
            details: {},
          },
        }),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(defect(FLAGGED_ID)) });
  });

  await page.goto('/field-flags');
  await page.getByTestId('field-flag-row').first().getByTestId('field-flag-confirm').click();
  await expect(page.getByText('already been reviewed as rejected')).toBeVisible({ timeout: 10_000 });
});

test('a platform-staff user with a viewer role is office too: entry, badge, queue', async ({ page }) => {
  // The backend treats staff as office regardless of per-org role; the nav
  // must use the same predicate, or the one notification a flag gets is
  // missing for exactly the people who run the platform.
  await mockUsersMe(page, 'viewer', true);
  await mockQueue(page);
  await page.goto('/field-flags');
  await expect(page.getByTestId('field-flags-count')).toContainText('2 flags waiting', {
    timeout: 10_000,
  });
  await expect(page.getByTestId('nav-field-flags-badge')).toHaveText('2');
});

test('a backend that ignores the filter is refused, not rendered as a queue', async ({ page }) => {
  // FastAPI ignores unknown query params: a backend older than #863 answers
  // with EVERY defect and a 200. Rows nobody flagged must not get a Confirm
  // button, and the badge must not show the org's defect total.
  await mockUsersMe(page, 'admin');
  await page.route(/\/api\/v1\/defects\?.*pending_field_assessment=true/, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [defect(FLAGGED_ID, { field_assessment: null, field_assessment_at: null })],
        total: 1,
      }),
    }),
  );
  await page.goto('/field-flags');
  await expect(page.getByTestId('field-flags-error')).toContainText('does not know this filter', {
    timeout: 10_000,
  });
  await expect(page.getByTestId('field-flag-row')).toHaveCount(0);
  await expect(page.getByTestId('nav-field-flags-badge')).toHaveText('!');
});

test('a 200 that did not record the decision is reported as a failure', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await mockQueue(page);
  await page.route(/\/api\/v1\/defects\/[^/?]+$/, (route: Route) => {
    if (route.request().method() === 'PATCH') {
      // The untouched row back with a 200 — what an older backend does with
      // a field it does not know.
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(defect(FLAGGED_ID)) });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(defect(FLAGGED_ID)) });
  });
  await page.goto('/field-flags');
  await page.getByTestId('field-flag-row').first().getByTestId('field-flag-confirm').click();
  await expect(page.getByText('did not record the decision')).toBeVisible({ timeout: 10_000 });
});

test('a viewer has no queue entry and gets a plain refusal on the page', async ({ page }) => {
  await mockUsersMe(page, 'viewer');
  let queueHits = 0;
  await page.route(/\/api\/v1\/defects\?.*pending_field_assessment=true/, (route: Route) => {
    queueHits += 1;
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [], total: 0 }) });
  });
  await page.goto('/field-flags');
  await expect(page.getByTestId('field-flags-forbidden')).toBeVisible({ timeout: 10_000 });
  await expect(page.getByTestId('nav-field-flags-badge')).toHaveCount(0);
  // A viewer's browser never polls a queue it cannot act on.
  expect(queueHits).toBe(0);
});

test('an empty queue says so rather than showing nothing', async ({ page }) => {
  await mockUsersMe(page, 'admin');
  await mockQueue(page, []);
  await page.goto('/field-flags');
  await expect(page.getByTestId('field-flags-empty')).toBeVisible({ timeout: 10_000 });
});
