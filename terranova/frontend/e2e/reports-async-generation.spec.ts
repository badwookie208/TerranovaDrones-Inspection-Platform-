import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Async report-generation UX (420MW-prep PR β).
 *
 * PR α (#245) landed the Postgres SKIP LOCKED job queue + worker; this
 * spec pins the frontend polling behavior: click Generate → progress
 * banner while pending/rendering → invalidate + hide banner + list the
 * fresh report on completed → inline failure banner + Retry on failed.
 *
 * We drive the polling clock via a per-test route counter — first poll
 * returns pending, second returns completed. Tests stay under 15s.
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';
const USER_ID = '00000000-0000-0000-0000-0000000000ee';
const INSP_ID = '00000000-0000-0000-0000-0000000000cc';
const REPORT_ID = '00000000-0000-0000-0000-0000000000ff';

function mockUsersMe(page: Page) {
  return page.route('**/api/v1/users/me', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: USER_ID,
        organization_id: ORG_ID,
        email: 'admin@test.dev',
        full_name: 'Test Admin',
        role: 'admin',
        created_at: NOW,
        updated_at: NOW,
      }),
    }),
  );
}

function stubSidebarDependencies(page: Page) {
  return Promise.all([
    page.route('**/api/v1/sites**', (route: Route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ items: [], total: 0 }),
      }),
    ),
    page.route('**/api/v1/dashboard**', (route: Route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({}),
      }),
    ),
  ]);
}

function mockInspectionsList(page: Page) {
  return page.route(
    (url) =>
      url.pathname === '/api/v1/inspections' && url.searchParams.has('page'),
    (route: Route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          items: [
            {
              id: INSP_ID,
              site_id: '00000000-0000-0000-0000-0000000000aa',
              inspection_date: '2026-06-01',
              status: 'processed',
              drone_model: 'M3T',
              pilot_name: 'Test Pilot',
            },
          ],
        }),
      }),
  );
}

const MOCK_REPORT = {
  id: REPORT_ID,
  inspection_id: INSP_ID,
  version: 1,
  pdf_url: 's3://bucket/report.pdf',
  generated_by: USER_ID,
  template_version: '2026.06.30',
  created_at: NOW,
  updated_at: NOW,
};

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
  await stubSidebarDependencies(page);
  await mockUsersMe(page);
  await mockInspectionsList(page);
});

test('happy path: click Generate → progress banner → completed → report listed + URL cleared', async ({
  page,
}) => {
  // The reports list starts empty; after the job completes and we
  // invalidate, we flip to returning the fresh report.
  let reportsReady = false;
  await page.route(
    `**/api/v1/inspections/${INSP_ID}/reports`,
    (route: Route) => {
      if (route.request().method() === 'POST') {
        // Old sync endpoint — PR β should not hit it.
        return route.fulfill({
          status: 500,
          body: 'sync endpoint should not be called after PR β',
        });
      }
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(reportsReady ? [MOCK_REPORT] : []),
      });
    },
  );

  // Enqueue returns 202 with the new job_id.
  await page.route(
    `**/api/v1/inspections/${INSP_ID}/reports/jobs`,
    (route: Route) =>
      route.fulfill({
        status: 202,
        contentType: 'application/json',
        body: JSON.stringify({ job_id: 42, status: 'pending' }),
      }),
  );

  // Poll returns pending once, then completed on the second call.
  // reportsReady flips at completion so the invalidated list picks
  // up the fresh row.
  let pollCount = 0;
  await page.route('**/api/v1/reports/jobs/42', (route: Route) => {
    pollCount += 1;
    if (pollCount === 1) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: 42,
          inspection_id: INSP_ID,
          status: 'pending',
          created_at: NOW,
          started_at: null,
          completed_at: null,
          error_message: null,
          report_id: null,
          attempt_count: 0,
          requested_by: USER_ID,
        }),
      });
    }
    reportsReady = true;
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 42,
        inspection_id: INSP_ID,
        status: 'completed',
        created_at: NOW,
        started_at: NOW,
        completed_at: NOW,
        error_message: null,
        report_id: REPORT_ID,
        attempt_count: 1,
        requested_by: USER_ID,
      }),
    });
  });

  await page.goto('/reports');
  await expect(
    page.getByRole('button', { name: /Generate report/ }),
  ).toBeVisible();

  await page.getByRole('button', { name: /Generate report/ }).click();

  // Progress banner appears once the enqueue returns + polling starts.
  await expect(page.getByTestId('report-job-progress')).toBeVisible();

  // Polling runs every 5s; wait long enough for the second poll to
  // land + the query invalidation to refresh the reports list.
  await expect(page.getByTestId('report-job-progress')).toBeHidden({
    timeout: 20_000,
  });
  await expect(page.getByText('Version 1')).toBeVisible();

  // URL param cleared on completion so a hard refresh doesn't poll a
  // done job.
  expect(new URL(page.url()).searchParams.has('job')).toBe(false);
});

test('failure path: click Generate → failed → inline banner + Retry', async ({
  page,
}) => {
  await page.route(
    `**/api/v1/inspections/${INSP_ID}/reports`,
    (route: Route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([]),
      }),
  );

  // The first enqueue returns job_id: 100 (fails). Retry enqueues a
  // fresh job_id: 101 which succeeds instantly.
  let enqueueCount = 0;
  await page.route(
    `**/api/v1/inspections/${INSP_ID}/reports/jobs`,
    (route: Route) => {
      enqueueCount += 1;
      const jobId = enqueueCount === 1 ? 100 : 101;
      return route.fulfill({
        status: 202,
        contentType: 'application/json',
        body: JSON.stringify({ job_id: jobId, status: 'pending' }),
      });
    },
  );

  // Job 100 completes as failed on the first poll.
  await page.route('**/api/v1/reports/jobs/100', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 100,
        inspection_id: INSP_ID,
        status: 'failed',
        created_at: NOW,
        started_at: NOW,
        completed_at: NOW,
        error_message:
          'RuntimeError: template rendering exhausted memory\nTraceback (most recent call last):\n  File "renderer.py"...',
        report_id: null,
        attempt_count: 1,
        requested_by: USER_ID,
      }),
    }),
  );

  // Job 101 stays pending — after Retry we only need to prove the
  // failure banner disappears + progress banner reappears.
  await page.route('**/api/v1/reports/jobs/101', (route: Route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 101,
        inspection_id: INSP_ID,
        status: 'pending',
        created_at: NOW,
        started_at: null,
        completed_at: null,
        error_message: null,
        report_id: null,
        attempt_count: 0,
        requested_by: USER_ID,
      }),
    }),
  );

  await page.goto('/reports');
  await page.getByRole('button', { name: /Generate report/ }).click();

  await expect(page.getByTestId('report-job-failure')).toBeVisible({
    timeout: 15_000,
  });
  await expect(
    page.getByRole('button', { name: 'Retry' }),
  ).toBeVisible();

  await page.getByRole('button', { name: 'Retry' }).click();

  // Failure banner clears; progress banner takes over.
  await expect(page.getByTestId('report-job-failure')).toBeHidden();
  await expect(page.getByTestId('report-job-progress')).toBeVisible();
  expect(enqueueCount).toBe(2);
});
