import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Managed-flight request (Move #4 PR β). An admin, on the inspection detail
 * page, requests a platform pilot to fly the inspection: opens the picker,
 * chooses a nearby pilot, and posts the dispatch request. Mocks the two new
 * endpoints (GET /pilots/available + POST managed-flight-request).
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';
const SITE_ID = '00000000-0000-0000-0000-0000000000aa';
const INSP_ID = '00000000-0000-0000-0000-0000000000cc';
const PILOT_ID = '00000000-0000-0000-0000-0000000000ff';

const INSPECTION = {
  id: INSP_ID,
  site_id: SITE_ID,
  inspection_date: NOW,
  status: 'processed',
  inspection_type: 'routine',
  drone_model: 'M3T',
  pilot_name: null,
  created_at: NOW,
  updated_at: NOW,
};

const SITE = {
  id: SITE_ID,
  name: 'Permian Solar',
  vertical: 'solar',
  centroid: { lat: 31.9, lng: -102.1 },
  capacity_mw: 100,
};

const PILOT = {
  id: PILOT_ID,
  name: 'Jordan Pilot',
  credential_level: 'part107_ir_insured',
  certifications: ['ITC-L1'],
  accepts_substation: false,
  service_radius_km: 500,
  distance_km: 12.4,
};

function installMocks(page: Page, opts: { role?: string; posted?: unknown[] } = {}) {
  const role = opts.role ?? 'admin';
  const posted = opts.posted ?? [];

  return page.route('**/api/v1/**', (route: Route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });

    if (path.endsWith('/users/me'))
      return json({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: ORG_ID,
        email: 'admin@test.dev',
        full_name: 'Admin',
        role,
        created_at: NOW,
        updated_at: NOW,
      });
    if (path === `/api/v1/inspections/${INSP_ID}`) return json(INSPECTION);
    if (path === `/api/v1/sites/${SITE_ID}`) return json(SITE);
    if (path === '/api/v1/pilots/available') return json([PILOT]);
    if (path === `/api/v1/inspections/${INSP_ID}/managed-flight-request`) {
      if (req.method() === 'GET') return json(null); // no request yet (PR γ read path)
      if (req.method() === 'POST') {
        posted.push(JSON.parse(req.postData() || '{}'));
        return json(
          {
            id: '00000000-0000-0000-0000-000000000abc',
            organization_id: ORG_ID,
            inspection_id: INSP_ID,
            pilot_id: PILOT_ID,
            requested_by_user_id: null,
            status: 'requested',
            notes: null,
            created_at: NOW,
            updated_at: NOW,
          },
          201,
        );
      }
    }
    return json({ items: [], total: 0 });
  });
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('admin requests a managed flight for an inspection', async ({ page }) => {
  const posted: unknown[] = [];
  await installMocks(page, { posted });
  await page.goto(`/inspections/${INSP_ID}`);

  // Admin sees the action and opens the picker.
  await page.getByTestId('request-managed-flight-button').click();
  const sheet = page.getByTestId('request-managed-flight-sheet');
  await expect(sheet).toBeVisible();

  // The nearby pilot is listed with distance; select it.
  const option = page.getByTestId(`pilot-option-${PILOT_ID}`);
  await expect(option).toContainText('Jordan Pilot');
  await expect(option).toContainText('12 km away');
  await option.click();

  await page.getByTestId('request-flight-notes').fill('Gate code 4821');
  await page.getByTestId('request-flight-submit').click();

  // Success toast + the POST carried the chosen pilot + notes.
  await expect(page.getByText(/request sent/i)).toBeVisible();
  expect(posted).toEqual([{ pilot_id: PILOT_ID, notes: 'Gate code 4821' }]);
});

test('non-admin does not see the request-managed-flight action', async ({ page }) => {
  await installMocks(page, { role: 'viewer' });
  await page.goto(`/inspections/${INSP_ID}`);

  // The "Open site" action still renders, but the admin-only button does not.
  await expect(page.getByText('Open site')).toBeVisible();
  await expect(page.getByTestId('request-managed-flight-button')).toHaveCount(0);
});
