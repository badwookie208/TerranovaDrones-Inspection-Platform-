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

const PAGE_SIZE = 200;
// Safety backstop only — substation sites/defects/bays are far below this.
// If ever hit we warn rather than silently truncate (the C3-class bug this
// helper exists to kill: every hook here used to fetch only page 1 and drop
// the rest — a site with >200 defects showed just the first 200).
const MAX_PAGES = 100;

/** Fetch every page of a Paginated list endpoint and return the full array.
 * Terminates on the first short page (< PAGE_SIZE), so it works whether or not
 * the endpoint reports `total`. Never silently caps at 200. */
async function fetchAllPages<T>(
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  api: any,
  path: string,
  baseQuery: Record<string, unknown>,
  errorMsg: string,
): Promise<T[]> {
  const items: T[] = [];
  for (let page = 1; page <= MAX_PAGES; page += 1) {
    const res = await api.GET(path, {
      params: { query: { ...baseQuery, page, page_size: PAGE_SIZE } },
    });
    if (res.error) throw new Error(errorMsg);
    const batch = ((res.data as { items?: T[] }).items ?? []) as T[];
    items.push(...batch);
    if (batch.length < PAGE_SIZE) return items; // last page reached
  }
  // eslint-disable-next-line no-console
  console.warn(
    `fetchAllPages(${path}): hit ${MAX_PAGES}-page cap at ${items.length} items; results may be truncated`,
  );
  return items;
}

export function useSubstationsListQuery() {
  const api = useApiClient();
  return useQuery({
    queryKey: ['substations', 'list'],
    queryFn: (): Promise<SiteRead[]> =>
      fetchAllPages<SiteRead>(
        api,
        '/api/v1/sites',
        { vertical: 'substation' },
        'Failed to load substations',
      ),
  });
}

export function useSubstationDefectsQuery(siteId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['substations', siteId, 'defects'],
    enabled: !!siteId,
    queryFn: (): Promise<SubstationDefect[]> =>
      fetchAllPages<SubstationDefect>(
        api,
        '/api/v1/defects',
        { site_id: siteId },
        'Failed to load defects',
      ),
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
    queryFn: (): Promise<BayAsset[]> =>
      fetchAllPages<BayAsset>(
        api,
        '/api/v1/assets',
        { site_id: siteId, asset_type: 'bay' },
        'Failed to load bays',
      ),
  });
}
