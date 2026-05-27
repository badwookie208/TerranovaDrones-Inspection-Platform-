'use client';

/**
 * Thin PostHog wrapper.
 *
 * - `initAnalytics()` is idempotent; safe to call from React effects.
 * - `track()` is a no-op when PostHog isn't configured, so call sites don't
 *   need to guard.
 * - `identify()` ties events to the current user; called once auth resolves.
 */
import type { PostHog } from 'posthog-js';

let posthog: PostHog | null = null;
let initialized = false;

export const POSTHOG_KEY = process.env.NEXT_PUBLIC_POSTHOG_KEY ?? '';
export const POSTHOG_HOST =
  process.env.NEXT_PUBLIC_POSTHOG_HOST || 'https://us.i.posthog.com';

export function isAnalyticsEnabled(): boolean {
  return !!POSTHOG_KEY;
}

export async function initAnalytics(): Promise<void> {
  if (initialized || !isAnalyticsEnabled() || typeof window === 'undefined') {
    return;
  }
  initialized = true;
  const mod = await import('posthog-js');
  posthog = mod.default;
  posthog.init(POSTHOG_KEY, {
    api_host: POSTHOG_HOST,
    capture_pageview: 'history_change',
    autocapture: false, // explicit events only — no noise
    persistence: 'localStorage+cookie',
    disable_session_recording: true, // opt-in per customer; do not default on
  });
}

export function track(event: string, props?: Record<string, unknown>): void {
  if (!posthog) return;
  posthog.capture(event, props);
}

export function identify(
  userId: string,
  traits?: Record<string, unknown>,
): void {
  if (!posthog) return;
  posthog.identify(userId, traits);
}

export function resetAnalytics(): void {
  if (!posthog) return;
  posthog.reset();
}

/** Capture a JS error / unhandled promise rejection. */
export function captureError(error: unknown, context?: Record<string, unknown>): void {
  if (!posthog) return;
  const err = error instanceof Error ? error : new Error(String(error));
  posthog.capture('feature_error', {
    message: err.message,
    stack: err.stack,
    ...context,
  });
}
