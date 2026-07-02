'use client';

import { useQuery } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

/** Inspection row returned by GET /api/v1/inspections (list) or
 * /api/v1/inspections/{id} (single). The *_count fields are populated only
 * on the list endpoint. */
export interface InspectionRow {
  id: string;
  site_id: string;
  inspection_date: string;
  status: string;
  /** routine | post_commissioning */
  inspection_type: string;
  pilot_name: string | null;
  drone_model: string | null;
  thermal_sensor: string | null;
  rgb_sensor: string | null;
  flight_altitude_m: number | null;
  gsd_cm: number | null;
  ambient_temp_c: number | null;
  irradiance_w_m2: number | null;
  wind_speed_ms: number | null;
  sky_conditions: string | null;
  capture_start: string | null;
  capture_end: string | null;
  orthomosaic_thermal_url: string | null;
  orthomosaic_rgb_url: string | null;
  raw_imagery_url: string | null;
  processing_log: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  defect_count: number | null;
  critical_defect_count: number | null;
  report_count: number | null;
}

export function useInspectionsListQuery(opts?: { siteId?: string }) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['inspections', 'list', opts?.siteId ?? 'all'],
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/inspections', {
        params: {
          query: opts?.siteId
            ? { site_id: opts.siteId, page: 1, page_size: 100 }
            : { page: 1, page_size: 100 },
        },
      });
      if (res.error) throw new Error('Failed to load inspections');
      return (res.data as { items: InspectionRow[] }).items;
    },
  });
}

export function useInspectionQuery(inspectionId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['inspection', inspectionId],
    enabled: !!inspectionId,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(`/api/v1/inspections/${inspectionId}`);
      if (res.error) throw new Error('Failed to load inspection');
      return res.data as InspectionRow;
    },
  });
}

/** IEC 62446-1 acceptance grade for a post-commissioning inspection.
 * Shape mirrors AcceptanceRead (GET /api/v1/inspections/{id}/acceptance). */
export interface InspectionAcceptance {
  grade: 'pass' | 'conditional' | 'fail';
  total_defects: number;
  critical_defects: number;
  defect_density_per_mw: number | null;
  reasons: string[];
}

/** Fetch the acceptance grade. Only enabled for post-commissioning
 * inspections — routine inspections don't surface an acceptance banner. */
export function useInspectionAcceptanceQuery(
  inspectionId: string | undefined,
  enabled: boolean,
) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['inspection', inspectionId, 'acceptance'],
    enabled: !!inspectionId && enabled,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(
        `/api/v1/inspections/${inspectionId}/acceptance`,
      );
      if (res.error) throw new Error('Failed to load acceptance grade');
      return res.data as InspectionAcceptance;
    },
  });
}

export function useDefectByIdQuery(defectId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['defect', defectId],
    enabled: !!defectId,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(`/api/v1/defects/${defectId}`);
      if (res.error) throw new Error('Failed to load defect');
      return res.data;
    },
  });
}

export function useReportByIdQuery(reportId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['report', reportId],
    enabled: !!reportId,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(`/api/v1/reports/${reportId}`);
      if (res.error) throw new Error('Failed to load report');
      return res.data as {
        id: string;
        inspection_id: string;
        version: number;
        pdf_url: string;
        generated_by: string | null;
        template_version: string | null;
        created_at: string;
        updated_at: string;
      };
    },
  });
}
