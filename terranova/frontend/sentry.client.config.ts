/**
 * Sentry initialization for the browser bundle.
 *
 * Loaded by @sentry/nextjs at app start. No-op when NEXT_PUBLIC_SENTRY_DSN
 * isn't set — that way local dev stays quiet without a Sentry project.
 *
 * If you also want errors captured via PostHog (already wired in
 * `lib/analytics.ts`), both can coexist. Sentry gets the full stack +
 * source-mapped frames; PostHog gets a tagged event for product-side
 * triage.
 */
import * as Sentry from '@sentry/nextjs';

const dsn = process.env.NEXT_PUBLIC_SENTRY_DSN;
if (dsn) {
  Sentry.init({
    dsn,
    environment: process.env.NEXT_PUBLIC_SENTRY_ENV ?? 'production',
    // Browser traces: low sample rate by default. Bump per cohort once we
    // have real traffic.
    tracesSampleRate: 0.1,
    // Session replay opt-in. Off by default — privacy-sensitive customer
    // imagery on screen.
    replaysOnErrorSampleRate: 0,
    replaysSessionSampleRate: 0,
  });
}
