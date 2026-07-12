'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export interface CurrentUser {
  id: string;
  organization_id: string;
  email: string;
  full_name: string | null;
  role: 'admin' | 'analyst' | 'viewer' | 'field_tech';
  /** Terranova cross-org staff — gates staff-only surfaces (e.g. /admin/quotes). */
  is_platform_staff: boolean;
  /** Whether Terranova emails this user the weekly digest (settings toggle). */
  weekly_digest_opt_in: boolean;
  created_at: string;
  updated_at: string;
}

export function useCurrentUser() {
  const api = useApiClient();

  return useQuery({
    queryKey: ['current-user'],
    queryFn: async (): Promise<CurrentUser> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/users/me');
      if (res.error) throw new Error('Failed to load current user');
      return res.data as CurrentUser;
    },
    // The role rarely changes mid-session; cache aggressively so every
    // role-gated nav check doesn't refetch.
    staleTime: 5 * 60 * 1000,
  });
}

/**
 * Update the current user's notification preferences (PATCH /users/me).
 * Currently just the weekly-digest opt-out. Invalidates the cached
 * current-user so the settings toggle reflects the persisted value.
 */
export function useUpdateNotificationPreferencesMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (prefs: { weekly_digest_opt_in: boolean }) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).PATCH('/api/v1/users/me', { body: prefs });
      if (res.error) throw new Error('Failed to update preferences');
      return res.data as CurrentUser;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['current-user'] });
    },
  });
}

/**
 * Whether the user may perform org-scoped DATA writes — create/edit sites,
 * change defect status, upload SCADA/logo. Mirrors the backend
 * `require_staff_or_role("admin","analyst")` gate: Terranova staff or an
 * own-org admin/analyst may write; viewers and field techs are read-only on
 * the web. Returns false while the user is still loading (undefined) so we
 * hide write controls rather than flash then revoke them.
 */
export function canEditData(me: CurrentUser | undefined): boolean {
  if (!me) return false;
  return me.is_platform_staff || me.role === 'admin' || me.role === 'analyst';
}
