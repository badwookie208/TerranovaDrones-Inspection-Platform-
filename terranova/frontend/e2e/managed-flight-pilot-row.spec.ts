import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Customer-facing pilot visibility (Move #4 PR γ). When a managed flight has
 * been requested, the inspection detail page shows a "Managed flight" card
 * naming the pilot + credentials + status. Any org role sees it; when there's
 * no request the card is absent.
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

const REQUEST_DETAIL = {
  id: '00000000-0000-0000-0000-000000000abc',
  inspection_id: INSP_ID,
  status: 'requested',
  notes: null,
  created_at: NOW,
  pilot: {
    id: PILOT_ID,
    name: 'Jordan Pilot',
    credential_level: 'part107_ir_insured',
    certifications: ['ITC-L1'],
    accepts_substation: false,
  },
};

function installMocks(page: Page, opts: { role?: string; request?: unknown } = {}) {
  const role = opts.role ?? 'viewer';
  const request = 'request' in opts ? opts.request : REQUEST_DETAIL;

  return page.route('**/api/v1/**', (route: Route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });

    if (path.endsWith('/users/me'))
      return json({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: ORG_ID,
        email: 'viewer@test.dev',
        full_name: 'Viewer',
        role,
        created_at: NOW,
        updated_at: NOW,
      });
    if (path === `/api/v1/inspections/${INSP_ID}`) return json(INSPECTION);
    if (path === `/api/v1/sites/${SITE_ID}`) return json(SITE);
    if (path === `/api/v1/inspections/${INSP_ID}/managed-flight-request`)
      return json(request);
    return json({ items: [], total: 0 });
  });
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('shows the assigned pilot to any org member (viewer)', async ({ page }) => {
  await installMocks(page); // role: viewer, request present
  await page.goto(`/inspections/${INSP_ID}`);

  const card = page.getByTestId('managed-flight-card');
  await expect(card).toBeVisible();
  await expect(card).toContainText('Jordan Pilot');
  await expect(card).toContainText('Thermal IR'); // credential tier label
  await expect(card).toContainText('requested'); // status
  // A viewer can't request one — that action is admin-only.
  await expect(page.getByTestId('request-managed-flight-button')).toHaveCount(0);
});

test('no card when there is no managed-flight request', async ({ page }) => {
  await installMocks(page, { request: null });
  await page.goto(`/inspections/${INSP_ID}`);

  // Wait for the page to finish loading (site name renders in the header),
  // then assert the card is absent.
  await expect(page.getByText('Permian Solar', { exact: false })).toBeVisible();
  await expect(page.getByTestId('managed-flight-card')).toHaveCount(0);
});
