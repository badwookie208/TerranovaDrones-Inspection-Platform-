import { test, expect, type Page, type Route } from '@playwright/test';

import { signInAsDevUser } from './fixtures/auth';

/**
 * Site technicians assignment (mobile Phase 0 P0.3). Admin assigns/removes a
 * field_tech to a site. Stateful mocks so assign → refetch → list updates.
 */

const NOW = new Date().toISOString();
const ORG_ID = '00000000-0000-0000-0000-0000000000bb';
const SITE_ID = '00000000-0000-0000-0000-0000000000aa';
const TECH_ID = '00000000-0000-0000-0000-0000000000dd';

const TECH = {
  id: TECH_ID,
  email: 'tech@test.dev',
  full_name: 'Field Tech',
  role: 'field_tech',
};

async function installMocks(page: Page) {
  const assigned: Array<typeof TECH> = [];

  await page.route('**/api/v1/**', (route: Route) => {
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
        role: 'admin',
        created_at: NOW,
        updated_at: NOW,
      });
    if (path === '/api/v1/users') return json([TECH]); // ?role=field_tech
    if (path === `/api/v1/sites/${SITE_ID}/technicians`) {
      if (req.method() === 'POST') {
        if (!assigned.find((t) => t.id === TECH_ID)) assigned.push(TECH);
        return route.fulfill({ status: 204, body: '' });
      }
      return json([...assigned]); // GET
    }
    if (path.startsWith(`/api/v1/sites/${SITE_ID}/technicians/`)) {
      // DELETE /technicians/{user_id}
      const idx = assigned.findIndex((t) => path.endsWith(t.id));
      if (idx >= 0) assigned.splice(idx, 1);
      return route.fulfill({ status: 204, body: '' });
    }
    if (path === `/api/v1/sites/${SITE_ID}`)
      return json({ id: SITE_ID, name: 'Test Site', vertical: 'solar', capacity_mw: 10 });
    return json({ items: [], total: 0 });
  });
}

test.beforeEach(async ({ page }) => {
  await signInAsDevUser(page);
});

test('admin can assign and remove a technician', async ({ page }) => {
  await installMocks(page);
  await page.goto(`/sites/${SITE_ID}/technicians`);

  await expect(page.getByText('Assign a technician')).toBeVisible();
  await expect(page.getByTestId('assigned-tech')).toHaveCount(0);

  // Assign.
  await page.getByTestId('tech-picker').selectOption(TECH_ID);
  await page.getByTestId('assign-btn').click();
  await expect(page.getByTestId('assigned-tech')).toHaveCount(1);
  await expect(
    page.getByTestId('assigned-tech').getByText('Field Tech'),
  ).toBeVisible();

  // Remove.
  await page.getByTestId(`remove-${TECH_ID}`).click();
  await expect(page.getByTestId('assigned-tech')).toHaveCount(0);
});
