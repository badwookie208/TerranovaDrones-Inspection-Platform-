'use client';

import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';
import type { ActivityKind } from '@/hooks/use-dashboard';

/**
 * The customer notifications feed (PR 2 of the notifications-hub arc).
 *
 * The backend feed is DERIVED — no notifications table — over the same three
 * event kinds the dashboard "recent activity" widget uses, so we reuse
 * `ActivityKind`. "Unread" is a single server-side watermark; each item
 * carries a `read` flag and the feed carries the aggregate `unread_count`.
 * See docs/scoping/customer-notifications-hub-2026-07-12.md.
 */
export type NotificationKind = ActivityKind;

export interface NotificationItem {
  kind: NotificationKind;
  timestamp: string;
  site_id: string;
  site_name: string;
  target_id: string;
  description: string;
  read: boolean;
}

export interface NotificationFeed {
  items: NotificationItem[];
  unread_count: number;
  read_at: string | null;
  limit: number;
  offset: number;
}

/**
 * Paginated notifications feed. Each page requests `pageSize` items at the
 * running offset; `getNextPageParam` stops when a page returns fewer than
 * `pageSize` (the backend caps `limit` at 100). The aggregate `unread_count`
 * + `read_at` are the same on every page, so callers read them from page 0.
 */
export function useNotificationsInfiniteQuery(pageSize = 30) {
  const api = useApiClient();
  return useInfiniteQuery({
    queryKey: ['notifications', 'feed', pageSize],
    initialPageParam: 0,
    queryFn: async ({ pageParam }): Promise<NotificationFeed> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/notifications', {
        params: { query: { limit: pageSize, offset: pageParam } },
      });
      if (res.error) throw new Error('Failed to load notifications');
      return res.data as NotificationFeed;
    },
    getNextPageParam: (lastPage) =>
      lastPage.items.length < pageSize
        ? undefined
        : lastPage.offset + lastPage.items.length,
  });
}

/**
 * Unread count for the sidebar badge. Polls every 60s so a customer sees a
 * new inspection/defect/report land without a manual refresh. Resilient by
 * design — an error resolves to 0 (no badge) rather than throwing, so an API
 * hiccup never blocks the sidebar from rendering (mirrors useIsPilotQuery).
 */
export function useUnreadNotificationsCountQuery() {
  const api = useApiClient();
  return useQuery({
    queryKey: ['notifications', 'unread-count'],
    retry: false,
    staleTime: 60 * 1000,
    refetchInterval: 60 * 1000,
    queryFn: async (): Promise<number> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/notifications/unread-count');
      if (res.error) return 0;
      return (res.data as { unread_count: number }).unread_count ?? 0;
    },
  });
}

/**
 * Mark the whole feed read (bump the server watermark to now). Invalidates
 * both the feed and the unread-count badge so they refresh to zero.
 */
export function useMarkNotificationsReadMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST('/api/v1/notifications/mark-read');
      if (res.error) throw new Error('Failed to mark notifications read');
      return res.data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['notifications'] });
    },
  });
}
