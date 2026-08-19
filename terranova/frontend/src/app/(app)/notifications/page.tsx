'use client';

import { useState } from 'react';
import Link from 'next/link';
import { AlertTriangle, ClipboardCheck, FileText } from 'lucide-react';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { cn } from '@/lib/utils';
import {
  useMarkNotificationsReadMutation,
  useNotificationsInfiniteQuery,
  type NotificationItem,
  type NotificationKind,
} from '@/hooks/use-notifications';

const KIND_LABELS: Record<NotificationKind, string> = {
  inspection_completed: 'Inspections',
  critical_defect_detected: 'Critical defects',
  report_generated: 'Reports',
};

// 'all' + the three kinds, in the order the filter chips render.
const FILTERS: Array<NotificationKind | 'all'> = [
  'all',
  'inspection_completed',
  'critical_defect_detected',
  'report_generated',
];

const ICONS: Record<NotificationKind, React.ReactNode> = {
  inspection_completed: <ClipboardCheck className="h-4 w-4 text-primary" />,
  critical_defect_detected: (
    <AlertTriangle className="h-4 w-4 text-severity-5" />
  ),
  report_generated: <FileText className="h-4 w-4 text-muted-foreground" />,
};

// Deep-link each notification to the surface that shows it — same targets as
// the dashboard "recent activity" feed (recent-activity.tsx).
const LINK_FOR_KIND: Record<NotificationKind, (item: NotificationItem) => string> = {
  inspection_completed: (item) => `/inspections#${item.target_id}`,
  critical_defect_detected: (item) =>
    `/sites/${item.site_id}#defect-${item.target_id}`,
  report_generated: (item) => `/reports#${item.target_id}`,
};

/**
 * The destination for a notification, or the feed itself when the kind is one
 * this build does not know.
 *
 * 🔴 This used to be a bare `LINK_FOR_KIND[item.kind](item)`, which throws
 * `LINK_FOR_KIND[item.kind] is not a function` and white-screens the WHOLE feed
 * for one unrecognised item. The backend owns this enum and deploys separately,
 * so adding a notification kind server-side would take the page down until the
 * frontend caught up.
 *
 * An unknown kind still RENDERS — the user reads the message, which is most of
 * the value — it just has nowhere specific to go.
 */
function linkForKind(item: NotificationItem): string {
  const build = LINK_FOR_KIND[item.kind];
  return build ? build(item) : '/notifications';
}

export default function NotificationsPage() {
  const {
    data,
    isLoading,
    error,
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
  } = useNotificationsInfiniteQuery();
  const markRead = useMarkNotificationsReadMutation();
  const [kindFilter, setKindFilter] = useState<NotificationKind | 'all'>('all');

  const pages = data?.pages ?? [];
  const allItems = pages.flatMap((p) => p.items);
  const unread = pages[0]?.unread_count ?? 0;
  const items =
    kindFilter === 'all'
      ? allItems
      : allItems.filter((i) => i.kind === kindFilter);

  return (
    <PageShell>
      <PageHeader
        title="Notifications"
        description="New inspections, critical defects, and reports across your portfolio."
        actions={
          <button
            type="button"
            onClick={() => markRead.mutate()}
            disabled={unread === 0 || markRead.isPending}
            className={cn(
              'rounded-md border border-border px-3 py-1.5 text-sm font-medium transition-colors',
              unread === 0 || markRead.isPending
                ? 'cursor-not-allowed text-muted-foreground'
                : 'text-foreground hover:bg-secondary/60',
            )}
          >
            {markRead.isPending ? 'Marking…' : 'Mark all read'}
          </button>
        }
      />

      {isLoading ? (
        <ul className="space-y-3">
          {[1, 2, 3, 4, 5].map((i) => (
            <li key={i} className="flex animate-pulse items-start gap-3 p-2">
              <div className="mt-1 h-4 w-4 rounded bg-muted" />
              <div className="flex-1 space-y-2">
                <div className="h-3 w-3/4 rounded bg-muted" />
                <div className="h-2 w-1/2 rounded bg-muted" />
              </div>
            </li>
          ))}
        </ul>
      ) : error ? (
        <div className="rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">
          {(error as Error).message}
        </div>
      ) : allItems.length === 0 ? (
        <NotificationsEmptyState />
      ) : (
        <div className="space-y-4">
          <div
            className="flex flex-wrap gap-2"
            role="group"
            aria-label="Filter notifications by type"
            data-testid="notification-filters"
          >
            {FILTERS.map((k) => (
              <button
                key={k}
                type="button"
                data-testid={`notification-filter-${k}`}
                aria-pressed={kindFilter === k}
                onClick={() => setKindFilter(k)}
                className={cn(
                  'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
                  kindFilter === k
                    ? 'border-primary bg-primary/10 text-foreground'
                    : 'border-border text-muted-foreground hover:bg-secondary/60',
                )}
              >
                {k === 'all' ? 'All' : KIND_LABELS[k]}
              </button>
            ))}
          </div>

          {items.length === 0 ? (
            <p
              data-testid="notifications-filter-empty"
              className="rounded-md border border-dashed border-border p-6 text-center text-sm text-muted-foreground"
            >
              No{' '}
              {KIND_LABELS[kindFilter as NotificationKind].toLowerCase()} in the
              loaded notifications.
              {hasNextPage ? ' Load more to keep looking.' : ''}
            </p>
          ) : (
            <ul
              className="space-y-2"
              role="list"
              data-testid="notifications-list"
            >
              {items.map((item) => (
                <li key={`${item.kind}:${item.target_id}`}>
                  <Link
                    href={linkForKind(item)}
                    data-read={item.read}
                    className={cn(
                      'flex items-start gap-3 rounded-md border p-3 transition-colors',
                      item.read
                        ? 'border-transparent hover:bg-muted/40'
                        : 'border-border bg-secondary/40 hover:bg-secondary/60',
                    )}
                  >
                    {!item.read && (
                      <span
                        aria-label="Unread"
                        className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-primary"
                      />
                    )}
                    <span className={cn('mt-0.5', item.read && 'ml-5')}>
                      {ICONS[item.kind]}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p
                        className={cn(
                          'truncate text-sm',
                          item.read
                            ? 'font-medium text-muted-foreground'
                            : 'font-semibold',
                        )}
                      >
                        {item.description}
                      </p>
                      <p className="mt-0.5 text-xs text-muted-foreground">
                        {item.site_name} · {relativeTime(item.timestamp)}
                      </p>
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          )}

          {hasNextPage && (
            <div className="flex justify-center pt-1">
              <button
                type="button"
                data-testid="notifications-load-more"
                onClick={() => fetchNextPage()}
                disabled={isFetchingNextPage}
                className={cn(
                  'rounded-md border border-border px-4 py-1.5 text-sm font-medium transition-colors',
                  isFetchingNextPage
                    ? 'cursor-not-allowed text-muted-foreground'
                    : 'text-foreground hover:bg-secondary/60',
                )}
              >
                {isFetchingNextPage ? 'Loading…' : 'Load more'}
              </button>
            </div>
          )}
        </div>
      )}
    </PageShell>
  );
}

function NotificationsEmptyState() {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div className="rounded-lg border border-dashed border-border bg-card/40 p-12 text-center text-sm text-muted-foreground">
      {isDev ? (
        <>
          No notifications yet — seed the dev dataset (inspections / critical
          defects / reports) to populate the feed.
        </>
      ) : (
        <>
          You&apos;re all caught up. New inspections, critical defects, and
          reports will appear here as your inspection coordinator processes
          flights for your portfolio.
        </>
      )}
    </div>
  );
}

// Mirrors recent-activity.tsx's formatter (kept local to avoid coupling the
// notifications page to a dashboard-internal helper).
function relativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  const now = Date.now();
  const seconds = Math.floor((now - then) / 1000);
  if (seconds < 60) return 'just now';
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days}d ago`;
  const months = Math.floor(days / 30);
  if (months < 12) return `${months}mo ago`;
  return `${Math.floor(months / 12)}y ago`;
}
