'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export interface OrgNode {
  id: string;
  name: string;
  slug: string;
  parent_org_id: string | null;
}

/** Direct sub-orgs of an org (GET /organizations/{id}/sub-orgs). */
export function useSubOrgsQuery(orgId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['sub-orgs', orgId],
    enabled: !!orgId,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(
        `/api/v1/organizations/${orgId}/sub-orgs`,
      );
      if (res.error) throw new Error('Failed to load sub-organizations');
      return res.data as OrgNode[];
    },
  });
}

export interface CreateSubOrgInput {
  name: string;
  slug: string;
}

/** Create a sub-org under a parent (POST /organizations/{parent}/sub-orgs). */
export function useCreateSubOrgMutation(parentOrgId: string | undefined) {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: CreateSubOrgInput) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST(
        `/api/v1/organizations/${parentOrgId}/sub-orgs`,
        { body: input },
      );
      if (res.error) {
        // Surface the server's reason (409 duplicate slug / depth, 403).
        const detail =
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          (res.error as any)?.detail ?? 'Failed to create sub-organization';
        throw new Error(
          typeof detail === 'string' ? detail : 'Failed to create sub-organization',
        );
      }
      return res.data as OrgNode;
    },
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: ['sub-orgs', parentOrgId] }),
  });
}
