import { test, expect, type Page, type Route } from '@playwright/test';

import { installApiMocks, TEST_SITE_ID } from './fixtures/api-mocks';
import { signInAsDevUser } from './fixtures/auth';

/**
 * 🔴 THE OFFLINE QUEUE STORED A LIVE BEARER TOKEN.
 *
 * `QueuedMutation.authToken` was written verbatim into IndexedDB, survived
 * sign-out (nothing ever cleared the store), and was re-sent on replay. Two
 * consequences on a shared field tablet:
 *
 *   - the raw credential was readable from devtools by anyone holding the
 *     device, for as long as the token remained valid;
 *   - Tech A's queued writes replayed under A's token while B was the
 *     signed-in user, so the server recorded A for work done at B's session —
 *     audit-trail corruption on a platform that has to produce one.
 *
 * The queue now stores WHO enqueued a write and nothing else; the credential is
 * minted from the live session at replay time, and only the signed-in user's
 * own items are replayed.
 */

const DEFECT_ID = '00000000-0000-0000-0000-00000000e001';

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

async function queueOneWrite(page: Page) {
  await installApiMocks(page, {
    defects: [{ id: DEFECT_ID, lng: 100, lat: 100, severity: 4 }],
  });
  await page.goto(`/sites/${TEST_SITE_ID}`);
  await expect(page.getByTestId('defect-rail-count')).toContainText('1', {
    timeout: 15_000,
  });
  await page.getByRole('button', { name: /Test action/ }).first().click();
  await expect(page.locator('#defect-status')).toBeVisible();

  // Sever the connection so the PATCH throws and takes the enqueue branch.
  await page.route(`**/api/v1/defects/${DEFECT_ID}`, (route: Route) =>
    route.request().method() === 'PATCH' ? route.abort('failed') : route.fallback(),
  );
  await page.locator('#defect-status').selectOption('resolved');
  await expect(page.getByText(/saved on this device only/i)).toBeVisible({
    timeout: 10_000,
  });
}

/** Every record currently sitting in the offline store. */
function readQueue(page: Page) {
  return page.evaluate<Record<string, unknown>[]>(() => {
    return new Promise((resolve, reject) => {
      const open = indexedDB.open('terranova-offline');
      open.onerror = () => reject(new Error('cannot open queue'));
      open.onsuccess = () => {
        const db = open.result;
        const rows = db.transaction('mutations').objectStore('mutations').getAll();
        rows.onsuccess = () => resolve(rows.result as Record<string, unknown>[]);
        rows.onerror = () => reject(new Error('cannot read queue'));
      };
    });
  });
}

// --------------------------------------------------------------------------- //
// ⭐ No credential at rest                                                     //
// --------------------------------------------------------------------------- //

test('a queued write stores who made it, never their token', async ({ page }) => {
  await queueOneWrite(page);

  const rows = await readQueue(page);
  expect(rows.length).toBe(1);
  const row = rows[0];
  if (!row) throw new Error('queue was empty after a queued write');

  // The defect itself.
  expect(String(row.url)).toContain(DEFECT_ID);

  // ⭐ THE ASSERTION. No credential field, and no value anywhere in the record
  // that looks like the bearer token this session is using. Checking the whole
  // serialised record rather than just the old field name means renaming the
  // field cannot make this pass while still leaking.
  expect(row.authToken).toBeUndefined();
  expect(JSON.stringify(row)).not.toContain('dev-');
  expect(JSON.stringify(row)).not.toMatch(/Bearer/i);

  // ...and it does record an owner, or nothing could ever be attributed.
  expect(row).toHaveProperty('ownerId');
  expect(row.ownerId).toBeTruthy();
});

// --------------------------------------------------------------------------- //
// ⭐ Another user's work is neither shown nor sent                             //
// --------------------------------------------------------------------------- //

const OTHER_DEFECT_ID = '00000000-0000-0000-0000-00000000e999';

test("a different user's queued write is left alone while ours replays", async ({ page }) => {
  await queueOneWrite(page);

  // Add a SECOND item belonging to somebody else — a tablet that changed hands.
  //
  // ⚠️ Both items matter. An earlier version of this test re-attributed the
  // ONLY item and asserted nothing replayed; it passed even with the owner
  // filter deleted, because the mount-time drain is itself gated on the
  // owner-scoped pending count, so nothing ran at all. Keeping one item of our
  // own guarantees the drain executes, which is the only way this test can
  // observe the filter.
  await page.evaluate((otherDefectId) => {
    return new Promise<void>((resolve, reject) => {
      const open = indexedDB.open('terranova-offline');
      open.onerror = () => reject(new Error('cannot open queue'));
      open.onsuccess = () => {
        const db = open.result;
        const store = db.transaction('mutations', 'readwrite').objectStore('mutations');
        store.add({
          kind: 'patch-defect',
          url: `http://localhost:8000/api/v1/defects/${otherDefectId}`,
          method: 'PATCH',
          ownerId: 'someone-else@example.com',
          jsonBody: JSON.stringify({ status: 'resolved' }),
          createdAt: Date.now(),
          label: 'someone else',
        });
        const done = store.transaction;
        done.oncomplete = () => resolve();
        done.onerror = () => reject(new Error('cannot seed the other user'));
      };
    });
  }, OTHER_DEFECT_ID);

  const patched: string[] = [];
  await page.route('**/api/v1/defects/*', async (route: Route) => {
    if (route.request().method() === 'PATCH') {
      patched.push(new URL(route.request().url()).pathname.split('/').pop() ?? '');
      return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
    }
    return route.fallback();
  });

  await page.reload();
  await expect(page.getByTestId('defect-rail-count')).toContainText('1', {
    timeout: 15_000,
  });

  // Ours goes...
  await expect.poll(() => patched, { timeout: 15_000 }).toContain(DEFECT_ID);
  // ...theirs never does.
  expect(patched, "another user's write was replayed under this session").not.toContain(
    OTHER_DEFECT_ID,
  );

  // Skipped, not destroyed: their record survives for them to sync later.
  const rows = await readQueue(page);
  expect(rows.length).toBe(1);
  expect(rows[0]?.ownerId).toBe('someone-else@example.com');
});

// --------------------------------------------------------------------------- //
// The control                                                                  //
// --------------------------------------------------------------------------- //

test('the signed-in user\'s own queued write DOES replay', async ({ page }) => {
  // Without this, the test above would pass against a replay path that is
  // simply broken for everyone.
  await queueOneWrite(page);

  let replayed = 0;
  await page.route(`**/api/v1/defects/${DEFECT_ID}`, async (route: Route) => {
    if (route.request().method() === 'PATCH') {
      replayed += 1;
      return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
    }
    return route.fallback();
  });

  await page.reload();
  await expect(page.getByTestId('defect-rail-count')).toContainText('1', {
    timeout: 15_000,
  });

  await expect.poll(() => replayed, { timeout: 15_000 }).toBeGreaterThan(0);

  // Replayed successfully, so it is gone from the queue.
  await expect.poll(async () => (await readQueue(page)).length, {
    timeout: 15_000,
  }).toBe(0);
});
