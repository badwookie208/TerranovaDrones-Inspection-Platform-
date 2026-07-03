'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export interface Technician {
  id: string;
  email: string;
  full_name: string | null;
  role: string;
}

/** Technicians assigned to a site (GET /sites/{id}/technicians). */
export function useSiteTechniciansQuery(siteId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['site-technicians', siteId],
    enabled: !!siteId,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(
        `/api/v1/sites/${siteId}/technicians`,
      );
      if (res.error) throw new Error('Failed to load technicians');
      return res.data as Technician[];
    },
  });
}

/** All field_tech users in the org, to pick from (GET /users?role=field_tech). */
export function useOrgFieldTechsQuery() {
  const api = useApiClient();
  return useQuery({
    queryKey: ['org-field-techs'],
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/users', {
        params: { query: { role: 'field_tech' } },
      });
      if (res.error) throw new Error('Failed to load field technicians');
      return res.data as Technician[];
    },
  });
}

export function useAssignTechnicianMutation(siteId: string) {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (userId: string) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST(
        `/api/v1/sites/${siteId}/technicians`,
        { body: { user_id: userId } },
      );
      if (res.error) throw new Error('Failed to assign technician');
    },
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: ['site-technicians', siteId] }),
  });
}

export function useUnassignTechnicianMutation(siteId: string) {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (userId: string) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).DELETE(
        `/api/v1/sites/${siteId}/technicians/${userId}`,
      );
      if (res.error) throw new Error('Failed to remove technician');
    },
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: ['site-technicians', siteId] }),
  });
}
