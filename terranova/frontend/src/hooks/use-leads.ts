'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export type LeadStatus =
  | 'new'
  | 'contacted'
  | 'qualified'
  | 'converted'
  | 'declined';

export interface Lead {
  id: number;
  created_at: string;
  name: string;
  email: string;
  vertical: string;
  capacity_mw: number | null;
  location: string;
  description: string;
  status: LeadStatus;
  source: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  reviewer_note: string | null;
}

/** All leads across the funnel (staff, GET /leads), newest first. */
export function useLeadsQuery(status?: LeadStatus | 'all') {
  const api = useApiClient();
  return useQuery({
    queryKey: ['leads', status ?? 'all'],
    queryFn: async () => {
      const query =
        status && status !== 'all' ? `?status=${status}` : '';
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(`/api/v1/leads${query}`);
      if (res.error) throw new Error('Failed to load leads');
      return res.data as { items: Lead[]; total: number };
    },
  });
}

/** Staff triage (PATCH /leads/{id}) — set status and/or reviewer note. */
export function useTriageLeadMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: {
      id: number;
      status?: LeadStatus;
      reviewer_note?: string;
    }) => {
      const { id, ...body } = input;
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).PATCH(`/api/v1/leads/${id}`, { body });
      if (res.error) throw new Error('Failed to update lead');
      return res.data as Lead;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['leads'] }),
  });
}
