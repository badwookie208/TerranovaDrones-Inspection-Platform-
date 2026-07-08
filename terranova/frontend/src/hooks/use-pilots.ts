'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

/** A pilot matched to a site by service radius (GET /pilots/available). */
export interface AvailablePilot {
  id: string;
  name: string;
  credential_level: string;
  certifications: string[];
  accepts_substation: boolean;
  service_radius_km: number;
  distance_km: number;
}

export interface ManagedFlightRequest {
  id: string;
  organization_id: string;
  inspection_id: string;
  pilot_id: string;
  requested_by_user_id: string | null;
  status: string;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

/** Customer-visible pilot fields (D6: named pilot + credentials). */
export interface PilotSummary {
  id: string;
  name: string;
  credential_level: string;
  certifications: string[];
  accepts_substation: boolean;
}

/** The managed-flight request on an inspection, with the pilot embedded. */
export interface ManagedFlightRequestDetail {
  id: string;
  inspection_id: string;
  status: string;
  notes: string | null;
  created_at: string;
  pilot: PilotSummary;
}

/** Human labels for the D2 credential tiers. */
export const CREDENTIAL_LABELS: Record<string, string> = {
  part107_insured: 'Part 107 · Insured',
  part107_ir_insured: 'Part 107 · Thermal IR · Insured',
  ir_l2_expert: 'ITC Level II · 50+ solar inspections',
};

export function credentialLabel(level: string): string {
  return CREDENTIAL_LABELS[level] ?? level;
}

/**
 * Pilots whose service radius reaches the given site point, nearest-first.
 * Disabled until we have coordinates — a site without a centroid can't match.
 */
export function useAvailablePilotsQuery(
  coords: { lat: number; lng: number } | null | undefined,
  acceptsSubstation: boolean,
  enabled = true,
) {
  const api = useApiClient();
  return useQuery({
    queryKey: [
      'pilots',
      'available',
      coords?.lat,
      coords?.lng,
      acceptsSubstation,
    ],
    enabled: enabled && !!coords,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/pilots/available', {
        params: {
          query: {
            site_lat: coords!.lat,
            site_lng: coords!.lng,
            accepts_substation: acceptsSubstation,
          },
        },
      });
      if (res.error) throw new Error('Failed to load available pilots');
      return res.data as AvailablePilot[];
    },
  });
}

/**
 * The latest managed-flight request + pilot for an inspection, or null when
 * none. Shares the `['inspection', id]` key prefix so the request mutation's
 * invalidation refetches this row (the pilot appears right after requesting).
 */
export function useManagedFlightRequestQuery(inspectionId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['inspection', inspectionId, 'managed-flight'],
    enabled: !!inspectionId,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(
        `/api/v1/inspections/${inspectionId}/managed-flight-request`,
      );
      if (res.error) throw new Error('Failed to load managed-flight request');
      return (res.data as ManagedFlightRequestDetail | null) ?? null;
    },
  });
}

export function useManagedFlightRequestMutation(inspectionId: string) {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({
      pilot_id,
      notes,
    }: {
      pilot_id: string;
      notes?: string;
    }) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST(
        `/api/v1/inspections/${inspectionId}/managed-flight-request`,
        { body: { pilot_id, notes } },
      );
      if (res.error) {
        const msg =
          typeof res.error === 'object' && res.error
            ? JSON.stringify(res.error)
            : 'Failed to request managed flight';
        throw new Error(msg);
      }
      return res.data as ManagedFlightRequest;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['inspection', inspectionId] });
    },
  });
}
