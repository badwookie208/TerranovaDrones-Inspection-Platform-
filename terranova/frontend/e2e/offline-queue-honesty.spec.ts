import { test, expect, type Route } from '@playwright/test';

import { installApiMocks, TEST_SITE_ID } from './fixtures/api-mocks';
import { signInAsDevUser } from './fixtures/auth';

/**
 * 🔴 A QUEUED WRITE WAS REPORTED AS A SAVED WRITE.
 *
 * `performJsonMutationOrQueue` catches ANY fetch failure — dropped connection,
 * VPN blip, CORS, backend down — writes the request into IndexedDB and
 * RESOLVES. The defect mutation then returned a synthetic success carrying
 * `_queued_offline: true`, a field whose only occurrence in the entire frontend
 * was the line that set it. So `onSuccess` ran and the analyst saw a green
 * "Status → resolved" over a change the server never received.
 *
 * Worse, the queue had no way to drain on this surface: `replayQueue()` is
 * called from exactly one component, `OnlineStatusBanner`, which was mounted
 * only in `app/field/layout.tsx`. A desktop write could sit in that browser's
 * IndexedDB indefinitely while the server still said `new`.
 *
 * These tests drive the real queue path — the PATCH is ABORTED, so `fetch`
 * genuinely throws rather than returning an error status, which is the only way
 * to reach the enqueue branch.
 */

const DEFECT_ID = '00000000-0000-0000-0000-00000000d001';

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

async function openFirstDefect(page: import('@playwright/test').Page) {
  await installApiMocks(page, {
    defects: [{ id: DEFECT_ID, lng: 100, lat: 100, severity: 4 }],
  });
  await page.goto(`/sites/${TEST_SITE_ID}`);
  await expect(page.getByTestId('defect-rail-count')).toContainText('1', {
    timeout: 15_000,
  });
  await page.getByRole('button', { name: /Test action/ }).first().click();
  await expect(page.locator('#defect-status')).toBeVisible();
}

/** Make the defect PATCH fail at the transport layer, as a real outage does. */
function severTheConnection(page: import('@playwright/test').Page) {
  return page.route(`**/api/v1/defects/${DEFECT_ID}`, (route: Route) =>
    route.request().method() === 'PATCH' ? route.abort('failed') : route.fallback(),
  );
}

// --------------------------------------------------------------------------- //
// ⭐ The lie                                                                    //
// --------------------------------------------------------------------------- //

test('a status change that never reached the server is not reported as saved', async ({
  page,
}) => {
  await openFirstDefect(page);
  await severTheConnection(page);

  await page.locator('#defect-status').selectOption('resolved');

  // It must say the write is local-only...
  await expect(page.getByText(/saved on this device only/i)).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByText(/has not reached the server yet/i)).toBeVisible();

  // ...and must NOT show the bare success message it used to show. Checking the
  // absence matters: adding a warning while leaving the green toast in place
  // would look fixed and still mislead.
  await expect(page.getByText(/^Status → resolved$/)).toHaveCount(0);
});

// (The field photo path takes the same `notifyWriteResult` contract. It is not
// asserted here because driving a camera file-input through Playwright would
// test the file picker, not the queue — and a test that only proves the page
// still renders is worse than none.)

// --------------------------------------------------------------------------- //
// ⭐ The queue must be able to drain on this surface                            //
// --------------------------------------------------------------------------- //

test('the desktop app surfaces pending writes instead of hiding them', async ({ page }) => {
  await openFirstDefect(page);
  await severTheConnection(page);

  await page.locator('#defect-status').selectOption('resolved');

  // OnlineStatusBanner is the ONLY caller of replayQueue() in the app. If it is
  // not mounted here, a desktop write has no path back to the server at all —
  // which was the state of the world. Its pending count appearing is the proof
  // it is mounted on the customer app, not just the field app.
  await expect(page.getByText(/pending change/i)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/not yet saved to the server/i)).toBeVisible();
});

test('a write that DOES reach the server still reports success', async ({ page }) => {
  // The control. Without it, a change that broke the success path entirely
  // would pass every assertion above.
  await openFirstDefect(page);

  await page.route(`**/api/v1/defects/${DEFECT_ID}`, async (route: Route) => {
    if (route.request().method() !== 'PATCH') return route.fallback();
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ id: DEFECT_ID, status: 'resolved' }),
    });
  });

  await page.locator('#defect-status').selectOption('resolved');

  await expect(page.getByText(/^Status → resolved$/)).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText(/saved on this device only/i)).toHaveCount(0);
  await expect(page.getByText(/pending change/i)).toHaveCount(0);
});
