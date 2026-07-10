'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { usePilotApiClient } from '@/lib/api';

/** The authenticated pilot's own profile (GET /pilot/me). */
export interface PilotMe {
  id: string;
  name: string;
  email: string;
  credential_level: string;
  certifications: string[];
  accepts_substation: boolean;
  status: string;
}

/** A dispatch request as the assigned pilot sees it (GET /pilot/requests). */
export interface PilotRequest {
  id: string;
  status: string;
  notes: string | null;
  created_at: string;
  inspection_id: string;
  inspection_date: string;
  site_name: string;
  site_location_text: string | null;
  customer_org_name: string;
}

/** The pilot-driven lifecycle actions (Move #4 δ.2). */
export type PilotAction = 'accept' | 'decline' | 'complete';

export function usePilotMeQuery() {
  const api = usePilotApiClient();
  return useQuery({
    queryKey: ['pilot', 'me'],
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/pilot/me');
      if (res.error) throw new Error('Failed to load pilot profile');
      return res.data as PilotMe;
    },
  });
}

/**
 * Whether the signed-in account is ALSO a marketplace pilot — used to gate the
 * "Pilot portal" nav link so only pilot-linked accounts see it. A non-pilot
 * gets 401/403 from /pilot/me; we treat that as `false` rather than an error
 * (no retry, no toast). Requires an actual pilot object (`id`) so a catch-all
 * 200 can't be mistaken for a pilot.
 */
export function useIsPilotQuery() {
  const api = usePilotApiClient();
  return useQuery({
    queryKey: ['pilot', 'is-pilot'],
    retry: false,
    staleTime: 5 * 60 * 1000,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/pilot/me');
      return !res.error && !!(res.data as PilotMe | undefined)?.id;
    },
  });
}

export function usePilotRequestsQuery() {
  const api = usePilotApiClient();
  return useQuery({
    queryKey: ['pilot', 'requests'],
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/pilot/requests');
      if (res.error) throw new Error('Failed to load dispatch requests');
      return res.data as PilotRequest[];
    },
  });
}

/**
 * Advance one of the pilot's requests (accept / decline / complete). On
 * success the request list is invalidated so the row's status + available
 * actions refresh.
 */
export function usePilotRequestActionMutation() {
  const api = usePilotApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({
      requestId,
      action,
    }: {
      requestId: string;
      action: PilotAction;
    }) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST(
        `/api/v1/pilot/requests/${requestId}/${action}`,
      );
      if (res.error) {
        const msg =
          typeof res.error === 'object' && res.error
            ? JSON.stringify(res.error)
            : `Failed to ${action} request`;
        throw new Error(msg);
      }
      return res.data as PilotRequest;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['pilot', 'requests'] });
    },
  });
}

/** Human labels for the D2 credential tiers (mirrors use-pilots.ts). */
export const PILOT_CREDENTIAL_LABELS: Record<string, string> = {
  part107_insured: 'Part 107 · Insured',
  part107_ir_insured: 'Part 107 · Thermal IR · Insured',
  ir_l2_expert: 'ITC Level II · 50+ solar inspections',
};

export function pilotCredentialLabel(level: string): string {
  return PILOT_CREDENTIAL_LABELS[level] ?? level;
}
