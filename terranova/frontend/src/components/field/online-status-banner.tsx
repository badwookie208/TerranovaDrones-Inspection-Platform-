'use client';

import { Cloud, CloudOff, Loader2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { toast } from 'sonner';

import { pendingCount, replayQueue } from '@/lib/offline-queue';
import { cn } from '@/lib/utils';

export function OnlineStatusBanner() {
  const [online, setOnline] = useState(
    typeof navigator !== 'undefined' ? navigator.onLine : true,
  );
  const [pending, setPending] = useState(0);
  const [replaying, setReplaying] = useState(false);

  useEffect(() => {
    const refresh = () =>
      pendingCount()
        .then(setPending)
        .catch(() => setPending(0));
    refresh();

    const drain = async () => {
      setReplaying(true);
      try {
        const r = await replayQueue();
        if (r.succeeded > 0) {
          toast.success(`Synced ${r.succeeded} pending change${r.succeeded === 1 ? '' : 's'}`);
        }
        if (r.failed > 0) {
          toast.error(
            `${r.failed} change${r.failed === 1 ? '' : 's'} failed to sync — will retry`,
          );
        }
      } finally {
        setReplaying(false);
        refresh();
      }
    };

    // 🔴 REPLAY ON MOUNT, not only on the `online` EVENT. That event fires on a
    // TRANSITION, so a queue carried over from an earlier session — tab closed
    // while offline, reopened later on a good connection — never saw one, and
    // those writes sat in IndexedDB indefinitely while this very banner claimed
    // they "will sync next request". Nothing implemented that claim.
    //
    // Guarded on a non-empty queue, so the ordinary case costs one IndexedDB
    // read and no network.
    pendingCount()
      .then((n) => {
        if (n > 0 && (typeof navigator === 'undefined' || navigator.onLine)) {
          return drain();
        }
        return undefined;
      })
      .catch(() => {
        /* queue unreadable — the 10s refresh below retries */
      });

    const onOnline = async () => {
      setOnline(true);
      await drain();
    };
    const onOffline = () => {
      setOnline(false);
    };

    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    const interval = setInterval(refresh, 10000);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
      clearInterval(interval);
    };
  }, []);

  // Nothing to surface when fully online + queue empty.
  if (online && pending === 0 && !replaying) return null;

  return (
    <div
      className={cn(
        'flex items-center gap-2 px-3 py-1.5 text-xs font-medium',
        online
          ? 'bg-amber-500/10 text-amber-800 dark:text-amber-300'
          : 'bg-destructive/10 text-destructive',
      )}
      role="status"
      aria-live="polite"
    >
      {replaying ? (
        <>
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          Syncing {pending} pending change{pending === 1 ? '' : 's'}…
        </>
      ) : online ? (
        <>
          <Cloud className="h-3.5 w-3.5" />
          {/* Was "will sync next request" — nothing triggered a sync on a
              request, so the sentence described a mechanism that did not
              exist. Replay now happens on reconnect and on load, which is
              what this says. */}
          {pending} pending change{pending === 1 ? '' : 's'} not yet saved to the server
          — keep this tab open
        </>
      ) : (
        <>
          <CloudOff className="h-3.5 w-3.5" />
          Offline — {pending} pending change{pending === 1 ? '' : 's'} queued for sync
        </>
      )}
    </div>
  );
}
