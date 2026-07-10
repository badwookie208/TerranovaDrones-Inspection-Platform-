'use client';

import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export interface DefectRead {
  id: string;
  inspection_id: string;
  asset_id: string | null;
  defect_type_id: string;
  severity: number;
  status: string;
  location: { lat: number; lng: number } | null;
  delta_temp_c: number | null;
  affected_module_count: number;
  thermal_image_url: string | null;
  rgb_image_url: string | null;
  estimated_power_loss_kw: number | null;
  estimated_annual_loss_usd: number | null;
  confidence: number | null;
  recommended_action: string | null;
  notes: string | null;
  correlation_notes: unknown[];
  acknowledged_at: string | null;
  acknowledged_by: string | null;
  resolved_at: string | null;
  /** Customer-visibility gate (PR 5). Staff can toggle; non-staff only ever
   * receive visible defects, so for them this is always true. */
  visible_to_customer?: boolean;
  created_at: string;
  updated_at: string;
}

export interface InspectionRead {
  id: string;
  site_id: string;
  inspection_date: string;
  status: string;
  drone_model: string | null;
  thermal_sensor: string | null;
  rgb_sensor: string | null;
  orthomosaic_thermal_url: string | null;
  orthomosaic_rgb_url: string | null;
  raw_imagery_url: string | null;
  processing_log: Record<string, unknown>;
}

export interface AssetCrumb {
  id: string;
  asset_type: string;
  name: string | null;
  external_id: string | null;
}

export interface AssetPath {
  defect_id: string;
  crumbs: AssetCrumb[];
}

const MAX_PAGE_SIZE = 200;

export function useSiteDefectsQuery(siteId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['defects', 'by-site', siteId],
    enabled: !!siteId,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/defects', {
        params: {
          query: { site_id: siteId, page: 1, page_size: MAX_PAGE_SIZE },
        },
      });
      if (res.error) throw new Error('Failed to load defects');
      return (res.data as { items: DefectRead[]; total: number }).items;
    },
  });
}

export function useSiteInspectionsQuery(siteId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['inspections', 'by-site', siteId],
    enabled: !!siteId,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/inspections', {
        params: { query: { site_id: siteId, page: 1, page_size: 50 } },
      });
      if (res.error) throw new Error('Failed to load inspections');
      return (res.data as { items: InspectionRead[] }).items;
    },
  });
}

export function useAssetPathQuery(defectId: string | null) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['defects', defectId, 'asset-path'],
    enabled: !!defectId,
    staleTime: 5 * 60_000, // hierarchy rarely changes
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(
        `/api/v1/defects/${defectId}/asset-path`,
      );
      if (res.error) throw new Error('Failed to load asset path');
      return res.data as AssetPath;
    },
  });
}

async function _resolveAuthToken(): Promise<string | null> {
  const devBypass = process.env.NEXT_PUBLIC_AUTH_DEV_BYPASS === 'true';
  if (devBypass) {
    const email = localStorage.getItem('terranova:dev_user_email');
    return email ? `dev-${email}` : null;
  }
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const w = window as any;
  return (await w.Clerk?.session?.getToken?.()) ?? null;
}

export function useDefectMutation(siteId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({
      defectId,
      patch,
    }: {
      defectId: string;
      patch: { status?: string; notes?: string | null };
    }) => {
      const { performJsonMutationOrQueue } = await import('@/lib/offline-queue');
      const baseUrl =
        process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';
      const token = await _resolveAuthToken();
      const result = await performJsonMutationOrQueue({
        url: `${baseUrl}/api/v1/defects/${defectId}`,
        method: 'PATCH',
        authToken: token,
        body: patch,
        kind: 'patch-defect',
        label: `Defect ${defectId.slice(0, 8)} ${
          patch.status ? `→ ${patch.status}` : 'notes'
        }`,
      });
      if (result.queued) {
        // Returning the patch shape lets the UI show optimistic state until
        // the queue replays and refetches the real defect.
        return {
          id: defectId,
          ...patch,
          _queued_offline: true,
        } as unknown as DefectRead;
      }
      const { response } = result;
      if (!response.ok) {
        throw new Error(`Failed to update defect (${response.status})`);
      }
      return (await response.json()) as DefectRead;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['defects', 'by-site', siteId] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
  });
}

/** Staff-only: publish/unpublish a defect to the customer
 * (POST /defects/{id}/visibility). require_staff on the backend. */
export function useSetDefectVisibilityMutation(defectId: string) {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (visible: boolean) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST(
        `/api/v1/defects/${defectId}/visibility`,
        { body: { visible } },
      );
      if (res.error) throw new Error('Failed to change visibility');
      return res.data as DefectRead;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['defect', defectId] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
  });
}
