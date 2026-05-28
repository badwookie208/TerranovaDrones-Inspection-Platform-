'use client';

import { useQuery } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export interface SiteRead {
  id: string;
  organization_id: string;
  name: string;
  vertical: string;
  location_text: string | null;
  centroid: { lat: number; lng: number } | null;
  capacity_mw: number | null;
  commissioned_date: string | null;
  module_count: number | null;
  module_wp: number | null;
  settings: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface PaginatedSites {
  items: SiteRead[];
  total: number;
  page: number;
  page_size: number;
}

export function useSitesQuery(params?: { page?: number; pageSize?: number }) {
  const page = params?.page ?? 1;
  const pageSize = params?.pageSize ?? 50;
  const api = useApiClient();

  return useQuery({
    queryKey: ['sites', page, pageSize],
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/sites', {
        params: { query: { page, page_size: pageSize } },
      });
      if (res.error) {
        throw new Error(
          typeof res.error === 'object' && res.error
            ? JSON.stringify(res.error)
            : 'Failed to load sites',
        );
      }
      return res.data as PaginatedSites;
    },
  });
}

export function useSiteQuery(siteId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['sites', siteId],
    enabled: !!siteId,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(`/api/v1/sites/${siteId}`);
      if (res.error) throw new Error('Failed to load site');
      return res.data as SiteRead;
    },
  });
}
