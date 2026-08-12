import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * 🔴 `/defects/[id]` RENDERED A SUBSTATION DEFECT WITH NO RESTRICTION MARKING.
 *
 * The backend has always sent `nerc_cip_classification` on this endpoint —
 * `DefectRead` extends `DefectBase`, which declares it. The frontend's own
 * `DefectRead` interface simply omitted the field, so the page could not show
 * what it was already being handed. Meanwhile `/substations/[id]`, which shows
 * strictly LESS about the same defect, displayed the badge correctly.
 *
 * The page is reachable from the inspection list, so a BCSI defect's imagery,
 * GPS and asset path were all viewable with nothing on screen saying the
 * material is restricted. Same shape as #634: the UI telling the customer
 * something untrue by omission.
 *
 * ⭐ The CSV case is the one that actually leaves the platform. A badge only
 * protects the person looking at the screen; the work-order export gets
 * emailed onward, and it carried no marking at all.
 */

const NOW = new Date().toISOString();
const DEFECT_ID = '00000000-0000-0000-0000-0000000000d2';

function buildDefect(nercCip: string | null) {
  return {
    id: DEFECT_ID,
    inspection_id: '00000000-0000-0000-0000-0000000000c1',
    asset_id: null,
    defect_type_id: '00000000-0000-0000-0000-0000000000a1',
    severity: 4,
    status: 'new',
    location: { lat: 32.0, lng: -102.0 },
    delta_temp_c: 18.4,
    affected_module_count: 1,
    thermal_image_url: null,
    rgb_image_url: null,
    estimated_power_loss_kw: null,
    estimated_annual_loss_usd: null,
    confidence: 0.91,
    recommended_action: 'Inspect bolted connection on B2 disconnect',
    notes: null,
    nerc_cip_classification: nercCip,
    correlation_notes: [],
    acknowledged_at: null,
    acknowledged_by: null,
    resolved_at: null,
    visible_to_customer: true,
    created_at: NOW,
    updated_at: NOW,
  };
}

async function setup(page: Page, nercCip: string | null) {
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
  await page.route(/\/api\/v1\/defects\/[^/]+$/, (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(buildDefect(nercCip)),
    }),
  );
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('a BCSI defect is marked as restricted on the detail page', async ({ page }) => {
  await setup(page, 'BCSI');
  await page.goto(`/defects/${DEFECT_ID}`);

  const badge = page.getByTestId('nerc-cip-badge');
  await expect(badge).toBeVisible();
  await expect(badge).toHaveText('BCSI');
  // The acronym alone means nothing to a reader who has not memorised it.
  await expect(badge).toHaveAttribute('title', /NERC CIP-011/);
});

test('a CEII defect is marked too', async ({ page }) => {
  await setup(page, 'CEII');
  await page.goto(`/defects/${DEFECT_ID}`);

  await expect(page.getByTestId('nerc-cip-badge')).toHaveText('CEII');
});

test('a solar defect shows no classification badge', async ({ page }) => {
  // The control. `null` means "this vertical has no such classification",
  // which must not be dressed up as an `unknown` marking — that would train
  // readers to ignore a badge that appears on every defect in the system.
  await setup(page, null);
  await page.goto(`/defects/${DEFECT_ID}`);

  await expect(
    page.getByRole('heading', { name: /Inspect bolted connection/ }),
  ).toBeVisible();
  await expect(page.getByTestId('nerc-cip-badge')).toHaveCount(0);
});

test('the exported work order carries the restriction marking', async ({ page }) => {
  await setup(page, 'BCSI');
  await page.goto(`/defects/${DEFECT_ID}`);

  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: /Export work order/ }).click();
  const download = await downloadPromise;

  const stream = await download.createReadStream();
  const chunks: Buffer[] = [];
  for await (const chunk of stream) chunks.push(chunk as Buffer);
  const csv = Buffer.concat(chunks).toString('utf-8');

  expect(csv, 'the exported CSV does not say the material is restricted')
    .toContain('NERC CIP classification');
  expect(csv).toContain('BCSI');
});

test('a solar work order does not invent a classification field', async ({ page }) => {
  await setup(page, null);
  await page.goto(`/defects/${DEFECT_ID}`);

  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: /Export work order/ }).click();
  const download = await downloadPromise;

  const stream = await download.createReadStream();
  const chunks: Buffer[] = [];
  for await (const chunk of stream) chunks.push(chunk as Buffer);
  const csv = Buffer.concat(chunks).toString('utf-8');

  expect(csv).not.toContain('NERC CIP');
  // ...but it is still a real export, not an empty file.
  expect(csv).toContain('Defect ID');
});
