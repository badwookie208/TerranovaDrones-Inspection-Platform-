'use client';

import { useQuery } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';
import type { SiteRead } from '@/hooks/use-sites';

/**
 * Substation-flavoured wrappers around the SaaS endpoints. Substation
 * sites are `Site` rows with `vertical='substation'`; the SaaS keeps
 * one Site table for all verticals (per the G1.γ.2 decision the two
 * surfaces stay clean-separated at the page layer, not the schema).
 *
 * Substation defects carry `nerc_cip_classification` (BCSI / CEII /
 * public / unknown / null). The backend role-gates visibility at
 * read time (G1.γ.1) so viewers see only NULL or 'public' classified
 * defects, admins + analysts see everything. The hook just returns
 * what the backend hands back.
 */

export interface SubstationDefect {
  id: string;
  inspection_id: string;
  asset_id: string | null;
  defect_type_id: string;
  severity: number;
  status: string;
  nerc_cip_classification: string | null;
  delta_temp_c: number | null;
  confidence: number | null;
  recommended_action: string | null;
  notes: string | null;
  source_detection_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedDefects {
  items: SubstationDefect[];
  total: number;
  page: number;
  page_size: number;
}

export function useSubstationsListQuery() {
  const api = useApiClient();
  return useQuery({
    queryKey: ['substations', 'list'],
    queryFn: async (): Promise<SiteRead[]> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/sites', {
        params: { query: { vertical: 'substation', page: 1, page_size: 200 } },
      });
      if (res.error) throw new Error('Failed to load substations');
      const body = res.data as { items: SiteRead[] };
      return body.items;
    },
  });
}

export function useSubstationDefectsQuery(siteId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['substations', siteId, 'defects'],
    enabled: !!siteId,
    queryFn: async (): Promise<SubstationDefect[]> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/defects', {
        params: { query: { site_id: siteId, page: 1, page_size: 200 } },
      });
      if (res.error) throw new Error('Failed to load defects');
      const body = res.data as PaginatedDefects;
      return body.items;
    },
  });
}


export interface BayAsset {
  id: string;
  site_id: string;
  parent_id: string | null;
  external_id: string | null;
  asset_type: string;
  name: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export function useSubstationBaysQuery(siteId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['substations', siteId, 'bays'],
    enabled: !!siteId,
    queryFn: async (): Promise<BayAsset[]> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/assets', {
        params: {
          query: {
            site_id: siteId,
            asset_type: 'bay',
            page: 1,
            page_size: 200,
          },
        },
      });
      if (res.error) throw new Error('Failed to load bays');
      const body = res.data as { items: BayAsset[] };
      return body.items;
    },
  });
}
