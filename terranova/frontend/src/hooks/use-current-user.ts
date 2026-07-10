'use client';

import { useQuery } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export interface CurrentUser {
  id: string;
  organization_id: string;
  email: string;
  full_name: string | null;
  role: 'admin' | 'analyst' | 'viewer' | 'field_tech';
  /** Terranova cross-org staff — gates staff-only surfaces (e.g. /admin/quotes). */
  is_platform_staff: boolean;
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
