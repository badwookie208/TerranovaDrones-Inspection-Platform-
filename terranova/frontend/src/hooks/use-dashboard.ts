'use client';

import { useQuery } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export interface SiteAttention {
  site_id: string;
  site_name: string;
  capacity_mw: number | null;
  new_defects_since: number;
  open_critical_count: number;
  // null = the site has open defects and NONE of them carries a cost
  // estimate. `formatCurrency` renders that as an em dash. It is NOT $0 --
  // the backend used to coalesce it to 0 and the row then read "$0" beside a
  // non-zero critical count.
  estimated_annual_loss_usd: number | null;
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
  /**
   * NULLABLE ON PURPOSE. `null` means no open defect carries a loss estimate —
   * NOT that there is nothing to recover. Render it as an em dash, never as a
   * currency value; `formatCurrency` already does that for null.
   */
  total_annual_loss_usd: number | null;
  /** Open defects carrying a loss estimate, and the total open count. When
   *  they differ, the figure covers only part of the portfolio. */
  loss_estimate_defect_count: number;
  open_defect_count: number;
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
