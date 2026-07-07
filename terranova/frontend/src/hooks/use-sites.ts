'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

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
  nerc_cip_classification: string | null;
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

export function useSitesQuery(params?: {
  page?: number;
  pageSize?: number;
  vertical?: string;
}) {
  const page = params?.page ?? 1;
  const pageSize = params?.pageSize ?? 50;
  const vertical = params?.vertical;
  const api = useApiClient();

  return useQuery({
    queryKey: ['sites', page, pageSize, vertical],
    queryFn: async () => {
      const query: Record<string, string | number> = { page, page_size: pageSize };
      if (vertical) query.vertical = vertical;
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/sites', {
        params: { query },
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

export interface GeoPoint {
  lat: number;
  lng: number;
}

export interface CreateSiteInput {
  name: string;
  vertical: 'solar' | 'substation';
  capacity_mw?: number | null;
  module_count?: number | null;
  location_text?: string | null;
  centroid?: GeoPoint | null;
}

export function useCreateSiteMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: CreateSiteInput) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST('/api/v1/sites', { body: input });
      if (res.error) {
        const msg =
          typeof res.error === 'object' && res.error
            ? JSON.stringify(res.error)
            : 'Failed to create site';
        throw new Error(msg);
      }
      return res.data as SiteRead;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['sites'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
  });
}

/** Fields the edit form can change. All optional — only the ones sent are
 * updated (backend uses exclude_unset). `siteId` selects the target. */
export interface UpdateSiteInput {
  siteId: string;
  name?: string;
  vertical?: 'solar' | 'substation';
  capacity_mw?: number | null;
  module_count?: number | null;
  location_text?: string | null;
  centroid?: GeoPoint | null;
}

export function useUpdateSiteMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ siteId, ...body }: UpdateSiteInput) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).PATCH(`/api/v1/sites/${siteId}`, { body });
      if (res.error) {
        const msg =
          typeof res.error === 'object' && res.error
            ? JSON.stringify(res.error)
            : 'Failed to update site';
        throw new Error(msg);
      }
      return res.data as SiteRead;
    },
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ['sites'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
      if (data?.id) qc.invalidateQueries({ queryKey: ['sites', data.id] });
    },
  });
}

/** Delete a site. Admin-only on the backend (require_role("admin")); the UI
 * only surfaces the action to admins (the Terranova team). Destructive. */
export function useDeleteSiteMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (siteId: string) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).DELETE(`/api/v1/sites/${siteId}`);
      if (res.error) {
        const msg =
          typeof res.error === 'object' && res.error
            ? JSON.stringify(res.error)
            : 'Failed to delete site';
        throw new Error(msg);
      }
      return siteId;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['sites'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
  });
}
