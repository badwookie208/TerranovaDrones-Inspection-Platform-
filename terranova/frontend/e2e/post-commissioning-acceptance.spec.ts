import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Post-commissioning acceptance display (arc γ.2).
 *
 * The inspection detail page shows an IEC 62446-1 acceptance banner
 * (pass/conditional/fail + reasons) for post-commissioning inspections,
 * fetched from GET /api/v1/inspections/{id}/acceptance. Routine inspections
 * show no banner.
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';
const SITE_ID = '00000000-0000-0000-0000-0000000000aa';
const INSP_ID = '00000000-0000-0000-0000-0000000000cc';

function inspection(inspectionType: string) {
  return {
    id: INSP_ID,
    site_id: SITE_ID,
    inspection_date: NOW,
    status: 'processed',
    inspection_type: inspectionType,
    pilot_name: 'Pilot Pete',
    drone_model: 'DJI M30T',
    thermal_sensor: null,
    rgb_sensor: null,
    flight_altitude_m: null,
    gsd_cm: null,
    ambient_temp_c: null,
    irradiance_w_m2: null,
    wind_speed_ms: null,
    sky_conditions: null,
    capture_start: null,
    capture_end: null,
    orthomosaic_thermal_url: null,
    orthomosaic_rgb_url: null,
    raw_imagery_url: null,
    processing_log: {},
    created_at: NOW,
    updated_at: NOW,
    defect_count: 0,
    critical_defect_count: 0,
    report_count: 0,
  };
}

const FAIL_ACCEPTANCE = {
  grade: 'fail',
  total_defects: 5,
  critical_defects: 1,
  defect_density_per_mw: 0.05,
  reasons: ['1 critical defect(s) (severity ≥ 4) require remediation before acceptance'],
};

async function installMocks(page: Page, inspectionType: string) {
  await page.route('**/api/v1/**', (route: Route) => {
    const path = new URL(route.request().url()).pathname;
    const json = (body: unknown) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(body),
      });

    if (path.endsWith('/users/me'))
      return json({
        id: '00000000-0000-0000-0000-0000000000ee',
        organization_id: ORG_ID,
        email: 'admin@test.dev',
        full_name: 'Test Admin',
        role: 'admin',
        created_at: NOW,
        updated_at: NOW,
      });
    if (path === `/api/v1/inspections/${INSP_ID}/acceptance`)
      return json(FAIL_ACCEPTANCE);
    if (path === `/api/v1/inspections/${INSP_ID}`)
      return json(inspection(inspectionType));
    if (path === `/api/v1/sites/${SITE_ID}`)
      return json({
        id: SITE_ID,
        name: 'Commissioning Site',
        vertical: 'solar',
        capacity_mw: 100,
      });
    if (path === '/api/v1/inspections') return json({ items: [], total: 0 });
    if (path === '/api/v1/sites') return json({ items: [], total: 0 });
    if (path === '/api/v1/defects') return json({ items: [], total: 0 });
    return json({});
  });
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('post-commissioning inspection shows the acceptance banner + grade', async ({
  page,
}) => {
  await installMocks(page, 'post_commissioning');
  await page.goto(`/inspections/${INSP_ID}`);

  await expect(
    page.getByText('Post-Commissioning Acceptance', { exact: false }),
  ).toBeVisible();
  await expect(page.getByText('FAIL', { exact: true })).toBeVisible();
  await expect(
    page.getByText('require remediation before acceptance', { exact: false }),
  ).toBeVisible();
});

test('routine inspection shows no acceptance banner', async ({ page }) => {
  await installMocks(page, 'routine');
  await page.goto(`/inspections/${INSP_ID}`);

  // Flight details is a stable anchor that renders for every inspection.
  await expect(page.getByText('Flight details')).toBeVisible();
  await expect(
    page.getByText('Post-Commissioning Acceptance', { exact: false }),
  ).toHaveCount(0);
});
