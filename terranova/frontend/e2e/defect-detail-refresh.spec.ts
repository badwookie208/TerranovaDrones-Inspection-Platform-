import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * 🔴 CHANGING A DEFECT'S STATUS ON `/defects/[id]` DID NOT STICK ON SCREEN.
 *
 * The page calls `useDefectMutation(undefined)` — it has no site id — and that
 * hook only invalidated `['defects','by-site', siteId]` and `['dashboard']`.
 * The page reads `['defect', id]`. React Query's partial match compares element
 * 2 (`undefined` vs the real site id), so nothing this page renders was ever
 * invalidated.
 *
 * Result: a green "Status → resolved" toast, then the controlled `<select>`
 * re-rendered `defect.status` from an untouched cache and visibly snapped back
 * to `new`. `refetchOnWindowFocus` is off, so it stayed wrong until a hard
 * reload — and the operator has every reason to believe the change was saved.
 *
 * ⭐ The correct pattern was TWENTY LINES AWAY: the visibility mutation in the
 * same file already invalidated `['defect', defectId]`.
 *
 * The mock below is STATEFUL — the PATCH updates what the subsequent GET
 * returns — so a page that fails to refetch shows demonstrably stale data
 * rather than merely "not the value we typed".
 */

const NOW = new Date().toISOString();
const DEFECT_ID = '00000000-0000-0000-0000-0000000000d1';

function buildDefect(status: string) {
  return {
    id: DEFECT_ID,
    inspection_id: '00000000-0000-0000-0000-0000000000c1',
    asset_id: null,
    defect_type_id: '00000000-0000-0000-0000-0000000000a1',
    severity: 4,
    status,
    location: null,
    delta_temp_c: 12.3,
    affected_module_count: 2,
    thermal_image_url: null,
    rgb_image_url: null,
    estimated_power_loss_kw: null,
    estimated_annual_loss_usd: null,
    confidence: 0.9,
    recommended_action: 'Replace bypass diode',
    notes: null,
    correlation_notes: [],
    acknowledged_at: null,
    acknowledged_by: null,
    resolved_at: null,
    visible_to_customer: true,
    created_at: NOW,
    updated_at: NOW,
  };
}

async function setup(page: Page) {
  const state = { status: 'new', gets: 0 };

  await page.route('**/api/v1/users/me', (route: Route) =>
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
  await page.route(/\/api\/v1\/defects\/[^/]+\/asset-path$/, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ defect_id: DEFECT_ID, crumbs: [] }),
    }),
  );
  // Registered last so it does not shadow /asset-path above.
  await page.route(/\/api\/v1\/defects\/[^/]+$/, async (route: Route) => {
    const req = route.request();
    if (req.method() === 'PATCH') {
      const body = req.postDataJSON() as { status?: string };
      if (body.status) state.status = body.status;
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(buildDefect(state.status)),
      });
    }
    state.gets += 1;
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(buildDefect(state.status)),
    });
  });

  return state;
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('a status change is reflected on the page, not just toasted', async ({ page }) => {
  const state = await setup(page);
  await page.goto(`/defects/${DEFECT_ID}`);

  const select = page.locator('#defect-status');
  await expect(select).toHaveValue('new');
  const getsBefore = state.gets;

  await select.selectOption('resolved');

  // ⭐ THE ASSERTION. Not "a toast appeared" — the control itself must still
  // read `resolved` once the dust settles. Before the fix it snapped back.
  await expect(select).toHaveValue('resolved', { timeout: 10_000 });

  // ...and it reads that way because the page went back to the server, not
  // because a local optimistic value happens to linger.
  expect(state.gets, 'the defect was never refetched after the change')
    .toBeGreaterThan(getsBefore);
  expect(state.status).toBe('resolved');
});

test('the server is the source of truth for what the page shows', async ({ page }) => {
  // The control, and the sharper version of the same question: if the backend
  // resolves the PATCH to something OTHER than what was requested (a workflow
  // rule, a normalisation), the page must show what the server actually holds.
  const state = await setup(page);
  await page.goto(`/defects/${DEFECT_ID}`);

  const select = page.locator('#defect-status');
  await expect(select).toHaveValue('new');

  // The backend accepts the change but stores a different value.
  await page.route(/\/api\/v1\/defects\/[^/]+$/, async (route: Route) => {
    const req = route.request();
    if (req.method() === 'PATCH') {
      state.status = 'acknowledged'; // not what the user picked
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(buildDefect(state.status)),
      });
    }
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(buildDefect(state.status)),
    });
  });

  await select.selectOption('resolved');

  await expect(select).toHaveValue('acknowledged', { timeout: 10_000 });
});
