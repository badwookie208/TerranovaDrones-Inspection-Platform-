'use client';

import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export interface CorrelationDefectRef {
  defect_id: string;
  severity: number;
  defect_code: string;
  affected_modules: number;
  estimated_annual_loss_usd: number | null;
  thermal_image_url: string | null;
}

export interface ProductionPoint {
  timestamp: string;
  kw_output: number;
  expected_kw: number | null;
}

export interface AssetCorrelation {
  asset_id: string;
  asset_type: string;
  asset_external_id: string | null;
  asset_name: string | null;
  days_observed: number;
  avg_kw_output: number;
  avg_expected_kw: number | null;
  underperformance_pct: number;
  underperformance_kw: number;
  linked_defects: CorrelationDefectRef[];
  daily_series: ProductionPoint[];
  finding_priority: number;
  finding_confidence: string;
  finding_summary: string;
  recommended_action: string;
  estimated_annual_loss_usd: number;
  estimated_recovery_kw: number;
  truck_roll_justified: boolean;
  payback_months_estimate: number | null;
  notes: string[];
}

export interface SiteCorrelation {
  site_id: string;
  window_days: number;
  assets: AssetCorrelation[];
  has_scada_data: boolean;
}

export function useCorrelationQuery(
  siteId: string | undefined,
  enabled: boolean = true,
) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['correlation', siteId],
    enabled: !!siteId && enabled,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(`/api/v1/sites/${siteId}/correlation`);
      if (res.error) throw new Error('Failed to load correlation');
      return res.data as SiteCorrelation;
    },
  });
}

export interface ScadaIngestResult {
  site_id: string;
  rows_parsed: number;
  rows_inserted: number;
  rows_skipped_unknown_asset: number;
  rows_skipped_invalid: number;
  unique_assets: number;
  skipped_asset_ids: string[];
}

export function useScadaUploadMutation(siteId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (file: File): Promise<ScadaIngestResult> => {
      // Use raw fetch — openapi-fetch's File handling is limited.
      const baseUrl =
        process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';

      const devBypass =
        process.env.NEXT_PUBLIC_AUTH_DEV_BYPASS === 'true';
      let token: string | null = null;
      if (devBypass) {
        const email = localStorage.getItem('terranova:dev_user_email');
        token = email ? `dev-${email}` : null;
      } else {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const w = window as any;
        token = (await w.Clerk?.session?.getToken?.()) ?? null;
      }

      const form = new FormData();
      form.append('file', file, file.name);

      const r = await fetch(
        `${baseUrl}/api/v1/sites/${siteId}/inverter-data`,
        {
          method: 'POST',
          body: form,
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        },
      );
      if (!r.ok) {
        const body = await r.text();
        throw new Error(`Upload failed (${r.status}): ${body.slice(0, 200)}`);
      }
      return (await r.json()) as ScadaIngestResult;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['correlation', siteId] });
    },
  });
}
