import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * EPC punch-list downloads (arc γ). The inspection detail page offers CSV + PDF
 * downloads (Bearer fetch → blob → download). This pins that clicking CSV
 * triggers a download of the mocked endpoint.
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';
const SITE_ID = '00000000-0000-0000-0000-0000000000aa';
const INSP_ID = '00000000-0000-0000-0000-0000000000cc';

function inspection() {
  return {
    id: INSP_ID,
    site_id: SITE_ID,
    inspection_date: NOW,
    status: 'processed',
    inspection_type: 'post_commissioning',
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
    defect_count: 1,
    critical_defect_count: 1,
    report_count: 0,
  };
}

async function installMocks(page: Page) {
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
      return json({
        grade: 'conditional',
        total_defects: 1,
        critical_defects: 1,
        defect_density_per_mw: 0.1,
        reasons: ['1 critical defect(s) require remediation before acceptance'],
      });
    if (path === `/api/v1/inspections/${INSP_ID}`) return json(inspection());
    if (path === `/api/v1/sites/${SITE_ID}`)
      return json({ id: SITE_ID, name: 'Commissioning Site', vertical: 'solar', capacity_mw: 100 });
    return json({ items: [], total: 0 });
  });

  // Registered after the catch-all so it takes precedence (last match wins).
  await page.route(
    `**/api/v1/inspections/${INSP_ID}/punch-list.csv`,
    (route: Route) =>
      route.fulfill({
        status: 200,
        contentType: 'text/csv',
        headers: {
          'content-disposition': 'attachment; filename="punch-list-site.csv"',
        },
        body: 'defect_id,defect_class,severity\nx,Multi-cell hotspot,4\n',
      }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('inspection detail offers punch-list downloads + CSV downloads', async ({
  page,
}) => {
  await installMocks(page);
  await page.goto(`/inspections/${INSP_ID}`);

  await expect(page.getByText('EPC Punch List')).toBeVisible();

  const downloadPromise = page.waitForEvent('download');
  await page.getByTestId('download-punch-csv').click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toContain('punch-list');
});
