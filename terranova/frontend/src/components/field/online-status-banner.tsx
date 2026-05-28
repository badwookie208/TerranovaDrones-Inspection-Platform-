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

    const onOnline = async () => {
      setOnline(true);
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
          {pending} pending change{pending === 1 ? '' : 's'} — will sync next request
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
