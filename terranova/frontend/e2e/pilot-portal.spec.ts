import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Pilot self-service portal (Move #4 PR δ.3). A marketplace pilot signs in,
 * sees their own dispatch queue, and accepts / declines / completes requests.
 * Mocks the pilot endpoints (GET /pilot/me, GET /pilot/requests, and the three
 * POST actions) with mutable state so an action refetches into the new status.
 */

const NOW = new Date().toISOString();

const ME = {
  id: '00000000-0000-0000-0000-0000000000f1',
  name: 'Pat Pilot',
  email: 'pilot@test.dev',
  credential_level: 'part107_ir_insured',
  certifications: ['ITC-L1'],
  accepts_substation: false,
  status: 'active',
};

function makeRequest(over: Partial<Record<string, unknown>> & { id: string }) {
  return {
    status: 'requested',
    notes: null,
    created_at: NOW,
    inspection_id: `insp-${over.id}`,
    inspection_date: NOW,
    site_name: 'Permian Solar A',
    site_location_text: 'Midland County, TX',
    customer_org_name: 'Orsted',
    ...over,
  };
}

type MockOpts = {
  requests?: ReturnType<typeof makeRequest>[];
  requestsStatus?: number;
  postedPaths?: string[];
};

function installMocks(page: Page, opts: MockOpts = {}) {
  const requests = opts.requests ?? [makeRequest({ id: 'r1' })];
  const postedPaths = opts.postedPaths ?? [];

  return page.route('**/api/v1/**', (route: Route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({
        status,
        contentType: 'application/json',
        body: JSON.stringify(body),
      });

    if (path === '/api/v1/pilot/me') return json(ME);

    if (path === '/api/v1/pilot/requests') {
      if (opts.requestsStatus && opts.requestsStatus >= 400) {
        return json({ error: 'boom' }, opts.requestsStatus);
      }
      return json(requests);
    }

    const action = path.match(
      /^\/api\/v1\/pilot\/requests\/([^/]+)\/(accept|decline|complete)$/,
    );
    if (action && req.method() === 'POST') {
      postedPaths.push(path);
      const [, id, verb] = action;
      const next =
        verb === 'accept' ? 'accepted' : verb === 'decline' ? 'declined' : 'completed';
      const row = requests.find((r) => r.id === id);
      if (row) row.status = next;
      return json(row ?? {}, 200);
    }

    return json({ items: [], total: 0 });
  });
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page, 'pilot@test.dev');
});

test('shows the pilot name and a requested dispatch with actions', async ({ page }) => {
  await installMocks(page);
  await page.goto('/pilots');

  await expect(page.getByTestId('pilot-name')).toContainText('Pat Pilot');
  await expect(page.getByTestId('pilot-name')).toContainText('Thermal IR');

  const card = page.getByTestId('pilot-request-r1');
  await expect(card).toContainText('Permian Solar A');
  await expect(card).toContainText('Orsted');
  await expect(page.getByTestId('request-status-r1')).toContainText('requested');
  await expect(page.getByTestId('accept-r1')).toBeVisible();
  await expect(page.getByTestId('decline-r1')).toBeVisible();
});

test('accepting a request moves it to accepted and swaps the action', async ({ page }) => {
  const postedPaths: string[] = [];
  await installMocks(page, { postedPaths });
  await page.goto('/pilots');

  await page.getByTestId('accept-r1').click();

  await expect(page.getByText(/request accepted/i)).toBeVisible();
  await expect(page.getByTestId('request-status-r1')).toContainText('accepted');
  // Accept/decline gone; complete now offered.
  await expect(page.getByTestId('accept-r1')).toHaveCount(0);
  await expect(page.getByTestId('decline-r1')).toHaveCount(0);
  await expect(page.getByTestId('complete-r1')).toBeVisible();
  expect(postedPaths).toEqual(['/api/v1/pilot/requests/r1/accept']);
});

test('declining a request moves it to declined with no further actions', async ({ page }) => {
  await installMocks(page);
  await page.goto('/pilots');

  await page.getByTestId('decline-r1').click();

  await expect(page.getByText(/request declined/i)).toBeVisible();
  await expect(page.getByTestId('request-status-r1')).toContainText('declined');
  await expect(page.getByTestId('accept-r1')).toHaveCount(0);
  await expect(page.getByTestId('decline-r1')).toHaveCount(0);
  await expect(page.getByTestId('complete-r1')).toHaveCount(0);
});

test('an accepted request can be marked complete', async ({ page }) => {
  const postedPaths: string[] = [];
  await installMocks(page, {
    requests: [makeRequest({ id: 'r2', status: 'accepted' })],
    postedPaths,
  });
  await page.goto('/pilots');

  await expect(page.getByTestId('accept-r2')).toHaveCount(0);
  await page.getByTestId('complete-r2').click();

  await expect(page.getByText(/request completed/i)).toBeVisible();
  await expect(page.getByTestId('request-status-r2')).toContainText('completed');
  await expect(page.getByTestId('complete-r2')).toHaveCount(0);
  expect(postedPaths).toEqual(['/api/v1/pilot/requests/r2/complete']);
});

test('terminal requests render no action buttons', async ({ page }) => {
  await installMocks(page, {
    requests: [
      makeRequest({ id: 'done', status: 'completed' }),
      makeRequest({ id: 'gone', status: 'declined' }),
    ],
  });
  await page.goto('/pilots');

  for (const id of ['done', 'gone']) {
    await expect(page.getByTestId(`pilot-request-${id}`)).toBeVisible();
    await expect(page.getByTestId(`accept-${id}`)).toHaveCount(0);
    await expect(page.getByTestId(`decline-${id}`)).toHaveCount(0);
    await expect(page.getByTestId(`complete-${id}`)).toHaveCount(0);
  }
});

test('renders the notes a customer attached to the dispatch', async ({ page }) => {
  await installMocks(page, {
    requests: [makeRequest({ id: 'r3', notes: 'Gate code 4821; call on arrival' })],
  });
  await page.goto('/pilots');

  await expect(page.getByTestId('pilot-request-r3')).toContainText('Gate code 4821');
});

test('empty queue shows the empty state', async ({ page }) => {
  await installMocks(page, { requests: [] });
  await page.goto('/pilots');

  await expect(page.getByTestId('pilot-requests-empty')).toBeVisible();
});

test('a failed requests load shows the error state', async ({ page }) => {
  await installMocks(page, { requestsStatus: 500 });
  await page.goto('/pilots');

  await expect(page.getByTestId('pilot-requests-error')).toBeVisible();
});

test('the portal offers a sign-out', async ({ page }) => {
  await installMocks(page);
  await page.goto('/pilots');

  await expect(page.getByTestId('pilots-root')).toBeVisible();
  await expect(page.getByTestId('pilot-sign-out')).toBeVisible();
});
