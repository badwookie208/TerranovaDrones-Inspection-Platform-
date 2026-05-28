'use client';

import { useMutation, useQueryClient } from '@tanstack/react-query';

import { performJsonMutationOrQueue } from '@/lib/offline-queue';

async function _resolveAuthToken(): Promise<string | null> {
  const devBypass = process.env.NEXT_PUBLIC_AUTH_DEV_BYPASS === 'true';
  if (devBypass) {
    const email = localStorage.getItem('terranova:dev_user_email');
    return email ? `dev-${email}` : null;
  }
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const w = window as any;
  return (await w.Clerk?.session?.getToken?.()) ?? null;
}

export interface BulkDefectUpdateResult {
  succeeded: number;
  queued: number;
  failed: number;
}

/**
 * Bulk-PATCH every defect in `defectIds` with the given partial payload.
 *
 * Runs serially (lightweight backpressure on the backend; n=tens to low
 * hundreds in practice) and routes through the offline queue so a tech
 * acknowledging 30 defects mid-roof keeps working if signal drops on
 * mutation 17.
 *
 * On every PATCH success, also flips that defect's `acknowledged_at` /
 * `resolved_at` on the server — the backend handles that transition
 * automatically (defect_service.update).
 */
export function useBulkDefectMutation(siteId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (args: {
      defectIds: string[];
      patch: { status?: string; notes?: string | null };
    }): Promise<BulkDefectUpdateResult> => {
      const baseUrl =
        process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';
      const token = await _resolveAuthToken();

      let succeeded = 0;
      let queued = 0;
      let failed = 0;
      for (const id of args.defectIds) {
        const result = await performJsonMutationOrQueue({
          url: `${baseUrl}/api/v1/defects/${id}`,
          method: 'PATCH',
          authToken: token,
          body: args.patch,
          kind: 'patch-defect',
          label: `Bulk: defect ${id.slice(0, 8)} ${
            args.patch.status ? `→ ${args.patch.status}` : 'notes'
          }`,
        });
        if (result.queued) {
          queued++;
        } else if (result.response.ok) {
          succeeded++;
        } else {
          failed++;
        }
      }
      return { succeeded, queued, failed };
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['defects', 'by-site', siteId] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
  });
}
