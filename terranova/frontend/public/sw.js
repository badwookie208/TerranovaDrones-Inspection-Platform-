/*
 * Terranova service worker.
 *
 * Targets the field-tech mobile view: a tech walking a roof / standing in
 * a tracker row often drops to no signal for minutes at a time. We:
 *
 *   1. Cache GET /api/v1/* responses with a stale-while-revalidate strategy
 *      so the defect list + slide-over render instantly even when offline.
 *   2. Cache static assets (Next.js shell, images, fonts) with cache-first
 *      so the app loads under intermittent connectivity.
 *
 * Mutations (POST / PATCH / DELETE) are NOT intercepted here. The app-level
 * offline queue in src/lib/offline-queue.ts handles them via IndexedDB so
 * we can give the user proper UI feedback (pending count, replay status)
 * — a service-worker-only approach blocks fetch and gives the caller less
 * to work with.
 */

const STATIC_CACHE = 'terranova-static-v1';
const API_CACHE = 'terranova-api-v1';

self.addEventListener('install', (event) => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      // Drop any caches from older SW versions.
      const names = await caches.keys();
      await Promise.all(
        names
          .filter((n) => n !== STATIC_CACHE && n !== API_CACHE)
          .map((n) => caches.delete(n)),
      );
      await self.clients.claim();
    })(),
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;

  // We only intercept GET. Mutations go to the network (and the app-level
  // queue catches them when offline).
  if (req.method !== 'GET') return;

  const url = new URL(req.url);

  // API requests: stale-while-revalidate (fast on second visit, current on
  // the next refetch).
  if (url.pathname.startsWith('/api/v1/')) {
    event.respondWith(staleWhileRevalidate(req, API_CACHE));
    return;
  }

  // Same-origin static / framework assets: cache-first.
  if (url.origin === self.location.origin) {
    event.respondWith(cacheFirst(req, STATIC_CACHE));
    return;
  }

  // Cross-origin (Mapbox tiles, MinIO images): let the browser's normal
  // HTTP cache handle them. Sub-optimal for offline; a future iteration
  // could pin a tile range for the current site.
});

async function staleWhileRevalidate(request, cacheName) {
  const cache = await caches.open(cacheName);
  const cached = await cache.match(request);

  const networkFetch = fetch(request)
    .then((response) => {
      // Only cache successful + same-origin responses.
      if (response && response.status === 200 && response.type === 'basic') {
        cache.put(request, response.clone()).catch(() => {});
      }
      return response;
    })
    .catch(() => cached);

  return cached || networkFetch;
}

async function cacheFirst(request, cacheName) {
  const cache = await caches.open(cacheName);
  const cached = await cache.match(request);
  if (cached) return cached;
  try {
    const response = await fetch(request);
    if (response && response.status === 200 && response.type === 'basic') {
      cache.put(request, response.clone()).catch(() => {});
    }
    return response;
  } catch (e) {
    // Both cache and network failed — surface a clear failure.
    return new Response('', { status: 503, statusText: 'Service Unavailable' });
  }
}
