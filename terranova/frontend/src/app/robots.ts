import type { MetadataRoute } from 'next';

/**
 * robots.txt for the customer SaaS surface.
 *
 * Today the entire SPA is auth-gated — there's no public landing page
 * yet (PR 1 of the polish bundle from customer-onboarding-newcomer-
 * assessment-2026-06-28 will add one). So we Disallow everything for
 * now, signalling to crawlers that there's nothing to index.
 *
 * When the landing page lands, flip this to Allow /, Disallow the
 * auth-gated paths individually (/dashboard, /sites, /inspections,
 * /reports, /audit, /settings, /substations, /defects, /field,
 * /sign-in, /sign-up, /help, /api).
 */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: '*',
      disallow: '/',
    },
  };
}
