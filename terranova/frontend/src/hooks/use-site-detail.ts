'use client';

import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';
import { resolveQueueIdentity } from '@/lib/queue-identity';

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
  /**
   * Substation-only NERC CIP marking (`BCSI` / `CEII` / `public` / `unknown`);
   * null for solar defects, which have no such classification.
   *
   * 🔑 The backend has ALWAYS sent this — `DefectRead` extends `DefectBase`,
   * which declares it (`backend/app/schemas/defect.py:45`). It was missing
   * from this interface only, so `/defects/[id]` rendered a substation
   * defect's imagery and GPS with no restriction marking at all, while the
   * substation-specific surfaces showed one. Same class of bug as #634.
   */
  nerc_cip_classification: string | null;
  correlation_notes: unknown[];
  acknowledged_at: string | null;
  acknowledged_by: string | null;
  resolved_at: string | null;
  /** "Field proposes, office confirms" (#863). The technician's proposal and
   * the office's answer live on the row; see lib/field-assessment.ts. */
  field_assessment: string | null;
  field_assessment_by: string | null;
  field_assessment_at: string | null;
  field_assessment_reason: string | null;
  field_assessment_review: string | null;
  field_assessment_reviewed_by: string | null;
  field_assessment_reviewed_at: string | null;
  dismissed_by: string | null;
  dismissed_at: string | null;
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

// Backend hard-caps page_size at 200 (`Query(50, ge=1, le=200)`) — this is
// the auth-adjacent Paginated contract and is NOT something the frontend
// changes. A site can have far more than 200 defects (a real flight —
// Permian has 292 hotspots), so a single page silently truncated the list.
// We now page through the *entire* result set here so every consumer of
// this hook gets the full, visibility-gated set the backend says exists.
const PAGE_SIZE = 200;
// Sanity cap on the number of pages we'll walk (200 * 100 = 20,000
// defects) so a pathological data set or a backend bug can't spin this
// into an infinite fetch loop. No real site should ever hit this — if one
// does, `truncated: true` surfaces it instead of failing silently again.
const MAX_PAGES = 100;

export interface PagedDefects {
  items: DefectRead[];
  /** Total visible-to-this-caller defect count reported by the backend. */
  total: number;
  /** True only if MAX_PAGES was hit before `items.length` reached `total`. */
  truncated: boolean;
}

export function useSiteDefectsQuery(siteId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['defects', 'by-site', siteId],
    enabled: !!siteId,
    queryFn: async (): Promise<PagedDefects> => {
      const items: DefectRead[] = [];
      let total = 0;
      let truncated = false;
      for (let page = 1; page <= MAX_PAGES; page += 1) {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const res = await (api as any).GET('/api/v1/defects', {
          params: {
            query: { site_id: siteId, page, page_size: PAGE_SIZE },
          },
        });
        if (res.error) throw new Error('Failed to load defects');
        const data = res.data as { items: DefectRead[]; total: number };
        items.push(...data.items);
        total = data.total;
        // Stop once we have everything, or if the backend returns an empty
        // page early (defensive — avoids looping on an off-by-one).
        if (data.items.length === 0 || items.length >= total) break;
        if (page === MAX_PAGES) truncated = true;
      }
      return { items, total, truncated };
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

/**
 * What a defect mutation resolved to.
 *
 * 🔴 `queuedOffline` REPLACES a field named `_queued_offline` that was written
 * by the mutation and read NOWHERE — the only grep hit in the entire frontend
 * was the line that set it. A PATCH that never reached the server therefore
 * resolved as an ordinary success, and every caller toasted "saved" over a
 * write sitting in IndexedDB.
 *
 * Putting it in the RETURN TYPE is the point: a caller that ignores it is now
 * making a visible choice rather than an invisible mistake.
 */
export type DefectMutationResult = DefectRead & { queuedOffline?: true };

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
      const { ownerId, token } = await resolveQueueIdentity();
      const result = await performJsonMutationOrQueue({
        url: `${baseUrl}/api/v1/defects/${defectId}`,
        method: 'PATCH',
        authToken: token,
        ownerId,
        body: patch,
        kind: 'patch-defect',
        label: `Defect ${defectId.slice(0, 8)} ${
          patch.status ? `→ ${patch.status}` : 'notes'
        }`,
      });
      if (result.queued) {
        // Returning the patch shape lets the UI show optimistic state until
        // the queue replays and refetches the real defect. The flag tells the
        // caller this has NOT reached the server yet — see DefectMutationResult.
        return {
          id: defectId,
          ...patch,
          queuedOffline: true,
        } as unknown as DefectMutationResult;
      }
      const { response } = result;
      if (!response.ok) {
        throw new Error(`Failed to update defect (${response.status})`);
      }
      return (await response.json()) as DefectMutationResult;
    },
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({ queryKey: ['defects', 'by-site', siteId] });
      // 🔴 THE DEFECT'S OWN KEY WAS NEVER INVALIDATED, so `/defects/[id]` --
      // which reads `['defect', id]` and calls this hook with `siteId`
      // undefined -- showed a success toast and then re-rendered the OLD
      // status from an untouched cache. The controlled `<select>` visibly
      // snapped back, and `refetchOnWindowFocus` is off, so it stayed wrong
      // until a hard reload.
      //
      // ⚠️ Keyed off `variables.defectId`, not the hook's `siteId` argument:
      // the row that changed is the one to refresh, whichever surface asked.
      // The visibility mutation immediately below already did exactly this —
      // the correct pattern was twenty lines away.
      qc.invalidateQueries({ queryKey: ['defect', variables.defectId] });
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
