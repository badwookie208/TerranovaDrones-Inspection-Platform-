'use client';

import Link from 'next/link';
import { AlertTriangle, ClipboardCheck, FileText } from 'lucide-react';

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import type { ActivityItem, ActivityKind } from '@/hooks/use-dashboard';

const ICONS: Record<ActivityKind, React.ReactNode> = {
  inspection_completed: <ClipboardCheck className="h-4 w-4 text-primary" />,
  critical_defect_detected: <AlertTriangle className="h-4 w-4 text-severity-5" />,
  report_generated: <FileText className="h-4 w-4 text-muted-foreground" />,
};

const LINK_FOR_KIND: Record<ActivityKind, (item: ActivityItem) => string> = {
  inspection_completed: (item) => `/inspections#${item.target_id}`,
  critical_defect_detected: (item) => `/sites/${item.site_id}#defect-${item.target_id}`,
  report_generated: (item) => `/reports#${item.target_id}`,
};

interface Props {
  items: ActivityItem[] | undefined;
  totalSites: number | undefined;
  isLoading: boolean;
}

export function RecentActivityFeed({ items, totalSites, isLoading }: Props) {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <Card aria-labelledby="recent-activity-title">
      <CardHeader>
        <CardTitle id="recent-activity-title" className="text-lg">
          Recent activity
        </CardTitle>
        <CardDescription>The last 15 events across your portfolio.</CardDescription>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <ul className="space-y-3">
            {[1, 2, 3, 4, 5].map((i) => (
              <li key={i} className="flex animate-pulse items-start gap-3">
                <div className="mt-1 h-4 w-4 rounded bg-muted" />
                <div className="flex-1 space-y-2">
                  <div className="h-3 w-3/4 rounded bg-muted" />
                  <div className="h-2 w-1/2 rounded bg-muted" />
                </div>
              </li>
            ))}
          </ul>
        ) : !items || items.length === 0 ? (
          totalSites === 0 ? (
            <p
              className="text-sm text-muted-foreground"
              data-testid="recent-activity-zero-sites"
            >
              {isDev
                ? 'No activity yet — seed the dev dataset to populate.'
                : 'Activity will appear here as your inspection coordinator processes flights for your portfolio.'}
            </p>
          ) : (
            <p className="text-sm text-muted-foreground">No recent activity.</p>
          )
        ) : (
          <ul className="space-y-3" role="list">
            {items.map((item) => (
              <li key={`${item.kind}:${item.target_id}`}>
                <Link
                  href={LINK_FOR_KIND[item.kind](item)}
                  className="block rounded-md p-2 -mx-2 hover:bg-muted/40 transition-colors"
                >
                  <div className="flex items-start gap-3">
                    <span className="mt-0.5">{ICONS[item.kind]}</span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium">
                        {item.description}
                      </p>
                      <p className="mt-0.5 text-xs text-muted-foreground">
                        {item.site_name} · {relativeTime(item.timestamp)}
                      </p>
                    </div>
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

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
