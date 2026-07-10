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

export interface OrgUser {
  id: string;
  email: string;
  full_name: string | null;
  role: string;
  organization_id: string;
}

/** Users across the caller's accessible tree (GET /users?scope=subtree) — for
 * the assign-to-sub-org move picker, so a user already IN a sub-org stays
 * selectable (and can be moved up or across). The own-org default of GET
 * /users is left to the technician-assignment picker. */
export function useOrgUsersQuery() {
  const api = useApiClient();
  return useQuery({
    queryKey: ['org-users', 'subtree'],
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/users', {
        params: { query: { scope: 'subtree' } },
      });
      if (res.error) throw new Error('Failed to load users');
      return res.data as OrgUser[];
    },
  });
}

function _moveError(res: { error?: unknown }, fallback: string): never {
  const detail =
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (res.error as any)?.detail ?? fallback;
  throw new Error(typeof detail === 'string' ? detail : fallback);
}

/** Move a site to another org node (POST /sites/{id}/move). */
export function useMoveSiteMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: { siteId: string; organizationId: string }) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST(
        `/api/v1/sites/${input.siteId}/move`,
        { body: { organization_id: input.organizationId } },
      );
      if (res.error) _moveError(res, 'Failed to move site');
      return res.data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sites'] }),
  });
}

/** Move a user to another org node (POST /users/{id}/move). */
export function useMoveUserMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: { userId: string; organizationId: string }) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST(
        `/api/v1/users/${input.userId}/move`,
        { body: { organization_id: input.organizationId } },
      );
      if (res.error) _moveError(res, 'Failed to move user');
      return res.data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['org-users'] }),
  });
}
