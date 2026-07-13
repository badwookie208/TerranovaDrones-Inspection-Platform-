'use client';

import { useQuery } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export interface SiteAttention {
  site_id: string;
  site_name: string;
  capacity_mw: number | null;
  new_defects_since: number;
  open_critical_count: number;
  estimated_annual_loss_usd: number;
  last_inspection_date: string | null;
}

export type ActivityKind =
  | 'inspection_completed'
  | 'critical_defect_detected'
  | 'report_generated';

export interface ActivityItem {
  kind: ActivityKind;
  timestamp: string;
  site_id: string;
  site_name: string;
  target_id: string;
  description: string;
}

export interface AcceptanceSummary {
  total: number;
  passed: number;
  conditional: number;
  failed: number;
}

export interface PortfolioDashboard {
  total_sites: number;
  total_annual_loss_usd: number;
  open_critical_defects: number;
  inspections_last_30_days: number;
  needs_attention: SiteAttention[];
  recent_activity: ActivityItem[];
  acceptance: AcceptanceSummary;
  since: string;
}

export function useDashboardQuery(sinceIso: string | null) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['dashboard', sinceIso ?? 'default'],
    staleTime: 30_000,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/dashboard/portfolio', {
        params: { query: sinceIso ? { since: sinceIso } : {} },
      });
      if (res.error) throw new Error('Dashboard failed to load');
      return res.data as PortfolioDashboard;
    },
  });
}
