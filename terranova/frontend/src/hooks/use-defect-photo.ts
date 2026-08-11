'use client';

import { useMutation, useQueryClient } from '@tanstack/react-query';

import { performFileUploadOrQueue } from '@/lib/offline-queue';
import { resolveQueueIdentity } from '@/lib/queue-identity';

export function useDefectPhotoUploadMutation(defectId: string, siteId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (file: File) => {
      const baseUrl =
        process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';
      const { ownerId, token } = await resolveQueueIdentity();

      const result = await performFileUploadOrQueue({
        url: `${baseUrl}/api/v1/defects/${defectId}/photos`,
        authToken: token,
        ownerId,
        file,
        kind: 'upload-defect-photo',
        label: `Photo for defect ${defectId.slice(0, 8)}`,
      });

      if (result.queued) {
        // `queuedOffline` matches the name the defect mutation uses, so callers
        // test one property for one concept. Two names for "this never reached
        // the server" is how one of them ends up unread — which is precisely
        // what happened to the defect mutation's `_queued_offline`.
        return { queuedOffline: true } as const;
      }
      const { response } = result;
      if (!response.ok) {
        throw new Error(
          `Photo upload failed (${response.status}): ${(await response.text()).slice(0, 200)}`,
        );
      }
      return response.json();
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['defects', 'by-site', siteId] });
    },
  });
}
