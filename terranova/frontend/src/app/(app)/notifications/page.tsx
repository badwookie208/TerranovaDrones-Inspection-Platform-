'use client';

import Link from 'next/link';
import { AlertTriangle, ClipboardCheck, FileText } from 'lucide-react';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { cn } from '@/lib/utils';
import {
  useMarkNotificationsReadMutation,
  useNotificationsQuery,
  type NotificationItem,
  type NotificationKind,
} from '@/hooks/use-notifications';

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

export default function NotificationsPage() {
  const { data, isLoading, error } = useNotificationsQuery();
  const markRead = useMarkNotificationsReadMutation();

  const items = data?.items ?? [];
  const unread = data?.unread_count ?? 0;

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
      ) : items.length === 0 ? (
        <NotificationsEmptyState />
      ) : (
        <ul className="space-y-2" role="list" data-testid="notifications-list">
          {items.map((item) => (
            <li key={`${item.kind}:${item.target_id}`}>
              <Link
                href={LINK_FOR_KIND[item.kind](item)}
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
                      item.read ? 'font-medium text-muted-foreground' : 'font-semibold',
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
