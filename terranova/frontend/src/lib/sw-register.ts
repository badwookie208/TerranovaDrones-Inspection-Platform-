'use client';

/**
 * Service worker registration.
 *
 * Skipped in development (Next.js dev server reloads + HMR don't play
 * nicely with a SW). Skipped when navigator.serviceWorker is missing.
 */
export async function registerServiceWorker(): Promise<void> {
  if (typeof window === 'undefined') return;
  if (!('serviceWorker' in navigator)) return;
  if (process.env.NODE_ENV === 'development') return;

  try {
    const reg = await navigator.serviceWorker.register('/sw.js', {
      scope: '/',
    });
    if (reg.installing) {
      // First install. Wait for it to take over.
    }
  } catch (e) {
    // SW registration is best-effort. The app still works without it.
    console.warn('[sw-register] failed:', e);
  }
}
