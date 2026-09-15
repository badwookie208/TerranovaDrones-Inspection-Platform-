import type { MetadataRoute } from 'next';

/**
 * robots.txt for the customer SaaS surface.
 *
 * Landing page at / is public + indexable. Everything behind auth
 * (dashboard, sites, inspections, reports, audit, settings, field
 * surfaces, substations, defects) is Disallowed — no value to
 * crawlers, just exposes route names to recon scans. Auth pages
 * themselves are also Disallowed (no canonical content to index).
 */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: '*',
      allow: ['/', '/pricing', '/get-started', '/get-started/thanks'],
      disallow: [
        '/api/',
        '/audit',
        '/dashboard',
        '/defects',
        '/dev-login',
        '/field',
        '/field-flags',
        '/inspections',
        '/reports',
        '/settings',
        '/sign-in',
        '/sign-up',
        '/sites',
        '/substations',
      ],
    },
  };
}
