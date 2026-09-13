import { test, expect } from '@playwright/test';

import { installApiMocks, TEST_SITE_ID } from './fixtures/api-mocks';
import { signInAsDevUser } from './fixtures/auth';

/**
 * A defect with no cost estimate must never be summed as costing zero.
 *
 * Three surfaces summed with `?? 0`, so an uncosted defect silently joined the
 * total as a real zero: the flight-detail KPI, this bulk-selection pill, and
 * the CSV export. The dashboard already distinguished null from zero; the fix
 * had never been propagated.
 *
 * The CSV is the sharp one — it leaves the platform, opens in a spreadsheet,
 * and is summed by the customer's own finance team, where `0.00` joins the
 * total and a blank cell is skipped.
 *
 * Seeds two costed defects ($120 each) and one uncosted (null), all inside the
 * lasso, so the honest total is $240 over 2 of 3 — never $240 presented as
 * complete, and never $360.
 */

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await installApiMocks(page, {
    defects: [
      { id: 'd-costed-1', lng: 100, lat: 100, annualLossUsd: 120 },
      { id: 'd-costed-2', lng: 75, lat: 80, annualLossUsd: 120 },
      { id: 'd-uncosted', lng: 90, lat: 90, annualLossUsd: null },
    ],
  });
});

async function lassoAll(page: import('@playwright/test').Page) {
  await page.goto(`/sites/${TEST_SITE_ID}`);
  const lassoButton = page.getByRole('button', { name: /Lasso/ });
  await expect(lassoButton).toBeVisible({ timeout: 10_000 });
  await lassoButton.click();

  const surface = page.getByRole('application', { name: /Lasso selection/ });
  await expect(surface).toBeVisible();
  const bbox = await surface.boundingBox();
  if (!bbox) throw new Error('Lasso surface has no bounding box');
  const px = (x: number) => bbox.x + x;
  const py = (y: number) => bbox.y + y;

  await page.mouse.move(px(50), py(50));
  await page.mouse.down();
  await page.mouse.move(px(150), py(50), { steps: 10 });
  await page.mouse.move(px(150), py(150), { steps: 10 });
  await page.mouse.move(px(50), py(150), { steps: 10 });
  await page.mouse.move(px(50), py(50), { steps: 10 });
  await page.mouse.up();

  await expect(page.locator('text=/3 selected/i').first()).toBeVisible({
    timeout: 5_000,
  });
}

test('the selection pill sums only what is costed, and says so', async ({
  page,
}) => {
  await lassoAll(page);

  const toolbar = page.getByRole('toolbar', { name: 'Bulk actions' });
  await expect(toolbar).toContainText('$240');
  // The uncosted defect must not silently inflate the total to $360 …
  await expect(toolbar).not.toContainText('$360');
  // … and the figure must not present itself as complete.
  await expect(toolbar).toContainText('2/3 costed');
});

test('the CSV export leaves an uncosted defect blank, not 0.00', async ({
  page,
}) => {
  await lassoAll(page);

  const toolbar = page.getByRole('toolbar', { name: 'Bulk actions' });
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    toolbar.getByRole('button', { name: /Export|CSV/i }).click(),
  ]);

  const stream = await download.createReadStream();
  const chunks: Buffer[] = [];
  for await (const chunk of stream) chunks.push(Buffer.from(chunk));
  const csv = Buffer.concat(chunks).toString('utf-8');

  const rows = csv.split('\n');
  const uncosted = rows.find((r) => r.includes('d-uncosted'));
  const costed = rows.find((r) => r.includes('d-costed-1'));
  expect(uncosted, csv).toBeTruthy();
  expect(costed, csv).toBeTruthy();

  // The costed row still carries its figure …
  expect(costed).toContain('"120.00"');
  // … and the uncosted row carries an EMPTY cell. `SUM` skips a blank; it
  // adds a 0.00, understating the customer's own total.
  expect(uncosted).not.toContain('0.00');
  expect(uncosted).toContain('"",');
});
