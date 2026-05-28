import type { Page } from '@playwright/test';

const DEV_USER_KEY = 'terranova:dev_user_email';

/**
 * Stamp the dev-bypass auth localStorage key so DevAuthProvider initializes
 * with a signed-in user. Must be called before navigation — uses
 * `addInitScript` so it runs in every document on this page (including
 * navigations).
 */
export async function signInAsDevUser(
  page: Page,
  email = 'tester@terranova.local',
): Promise<void> {
  await page.addInitScript(
    ({ key, value }) => {
      try {
        window.localStorage.setItem(key, value);
      } catch {
        /* localStorage may be unavailable in cross-origin contexts */
      }
    },
    { key: DEV_USER_KEY, value: email },
  );
}
