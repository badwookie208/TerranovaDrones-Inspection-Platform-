'use client';

import { useQuery } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';
import type { components } from '@/types/api';

export type SiteYoY = components['schemas']['SiteYoY'];
export type YoYInspectionPoint = components['schemas']['YoYInspectionPoint'];
export type YoYDelta = components['schemas']['YoYDelta'];

export function useSiteYoyQuery(siteId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['site-yoy', siteId],
    enabled: !!siteId,
    staleTime: 60_000,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(
        '/api/v1/sites/{site_id}/yoy',
        { params: { path: { site_id: siteId } } },
      );
      if (res.error) throw new Error('Failed to load YoY trend');
      return res.data as SiteYoY;
    },
  });
}
