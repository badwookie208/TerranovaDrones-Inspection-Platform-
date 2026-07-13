'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

/**
 * Customer team management (team-management-2026-07-12.md): an org admin lists
 * their org's members and invites / re-roles / (de)activates them. All routes
 * are admin-gated + scoped to the caller's own org on the backend.
 */
export type MemberRole = 'admin' | 'analyst' | 'viewer' | 'field_tech';

export interface TeamMember {
  id: string;
  organization_id: string;
  email: string;
  full_name: string | null;
  role: MemberRole;
  is_active: boolean;
}

export interface InviteResult {
  user: TeamMember;
  invited: boolean;
  invite_error: string | null;
}

// The backend raises HTTPException with a `detail` string (409 duplicate /
// last-admin, 403, 404); surface it so the UI can toast the real reason.
function errorMessage(res: { error?: unknown }, fallback: string): string {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const detail = (res.error as any)?.detail;
  return typeof detail === 'string' ? detail : fallback;
}

export function useTeamQuery() {
  const api = useApiClient();
  return useQuery({
    queryKey: ['team', 'members'],
    queryFn: async (): Promise<TeamMember[]> => {
      // Default scope=own → the caller's own org members (incl. inactive).
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/users');
      if (res.error) throw new Error('Failed to load team');
      return res.data as TeamMember[];
    },
  });
}

export function useInviteMemberMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: {
      email: string;
      full_name?: string;
      role: MemberRole;
    }): Promise<InviteResult> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST('/api/v1/users/invite', {
        body: input,
      });
      if (res.error) throw new Error(errorMessage(res, 'Failed to invite'));
      return res.data as InviteResult;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['team'] }),
  });
}

export function useManageMemberMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: {
      userId: string;
      role?: MemberRole;
      is_active?: boolean;
    }): Promise<TeamMember> => {
      const { userId, ...body } = input;
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).PATCH('/api/v1/users/{user_id}', {
        params: { path: { user_id: userId } },
        body,
      });
      if (res.error) throw new Error(errorMessage(res, 'Failed to update member'));
      return res.data as TeamMember;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['team'] }),
  });
}
