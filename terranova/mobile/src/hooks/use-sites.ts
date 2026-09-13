import { useAuth } from '@clerk/clerk-expo';
import { useCallback, useEffect, useState } from 'react';

import {
  countParkedOutbox,
  getLastSyncedAt,
  getMirrorSites,
  getSiteDefects,
  getSiteDetail,
  syncAssignedSites,
  syncSite,
  type SiteDefect,
  type MirrorSite,
  type SiteDetail,
} from '@/lib/db/sync';
import { parkedBannerText } from '@/lib/db/outbox-retry';

export type Site = MirrorSite;

/** The technician's assigned sites, offline-first (M3 β.2). Renders whatever the
 * SQLite mirror holds immediately, then syncs in the background: on success it
 * re-reads the mirror and stamps `lastSyncedAt`; offline, it keeps showing the
 * last synced copy with a soft notice. The mirror is filled by the Phase-0
 * delta sync (`syncAssignedSites`). */
export function useAssignedSites() {
  const { getToken } = useAuth();
  const [sites, setSites] = useState<Site[]>(() => getMirrorSites());
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(() =>
    getLastSyncedAt(),
  );
  // Queued work the server permanently refused. Seeded from the DB so it shows
  // on a cold start too, not only after a sync attempt.
  const [unsent, setUnsent] = useState<string | null>(() =>
    parkedBannerText(countParkedOutbox()),
  );

  const readMirror = useCallback(() => {
    setSites(getMirrorSites());
    setLastSyncedAt(getLastSyncedAt());
    setUnsent(parkedBannerText(countParkedOutbox()));
  }, []);

  const sync = useCallback(async () => {
    setSyncing(true);
    setError(null);
    try {
      const token = await getToken();
      const res = await syncAssignedSites(token);
      readMirror();
      // ⚠️ A parked item outranks a stale-pull notice: "we could not refresh"
      // is an inconvenience, "your work was not sent" is the thing the
      // technician has to act on, and it used to be shown as neither.
      // ⚠️ Count the WHOLE queue, not this pass. Already-parked rows are
      // excluded from the drain select, so `res.drain.parked` is 0 on every
      // sync after the one that parked them — reading it here would show the
      // warning once and then lose it while the work is still stranded.
      const stranded = countParkedOutbox();
      if (stranded > 0) {
        setError(parkedBannerText(stranded));
      } else if (res.failedSiteIds.length > 0) {
        setError('Some sites could not be updated. Showing the last synced copy.');
      }
    } catch {
      // The drain runs before the sites GET, so items can be parked in a pass
      // that then throws — re-read the mirror so the banner still reflects it.
      readMirror();
      const stranded = countParkedOutbox();
      setError(
        stranded > 0
          ? parkedBannerText(stranded)
          : 'Offline — showing your last synced sites.',
      );
    } finally {
      setSyncing(false);
    }
  }, [getToken, readMirror]);

  useEffect(() => {
    setLoading(false);
    void sync();
    // Run the initial load + sync ONCE on mount. `sync` is deliberately not a
    // dependency: Clerk's getToken is a fresh reference every render, so `sync`
    // is rebuilt every render, and depending on it would re-fire this effect
    // endlessly (Maximum update depth exceeded). Pull-to-refresh calls `sync`
    // directly; the initial mirror data comes from the useState initializer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return { sites, loading, syncing, error, unsent, lastSyncedAt, refresh: sync };
}

/** One site's cached detail + a background per-site sync (M3 β.2). M4 renders
 * the geolocated-defect map on top of this; for now it proves the per-site
 * delta lands in the mirror (defect count + last-synced time). */
export function useSiteDetail(siteId: string) {
  const { getToken } = useAuth();
  const [detail, setDetail] = useState<SiteDetail | null>(() =>
    getSiteDetail(siteId),
  );
  const [defects, setDefects] = useState<SiteDefect[]>(() =>
    getSiteDefects(siteId),
  );
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const readMirror = useCallback(() => {
    setDetail(getSiteDetail(siteId));
    setDefects(getSiteDefects(siteId));
  }, [siteId]);

  const sync = useCallback(async () => {
    setSyncing(true);
    setError(null);
    try {
      const token = await getToken();
      await syncSite(siteId, token);
      readMirror();
    } catch {
      setError('Offline — showing the last synced copy.');
    } finally {
      setSyncing(false);
    }
  }, [getToken, siteId, readMirror]);

  useEffect(() => {
    readMirror();
    void sync();
    // Re-run only when the site changes. `sync` is excluded on purpose (it's
    // rebuilt every render via getToken); including it would loop forever.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [siteId]);

  return { detail, defects, syncing, error, refresh: sync, reload: readMirror };
}
