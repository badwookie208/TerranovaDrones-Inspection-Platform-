'use client';

import { useMutation } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export interface FeedbackPayload {
  message: string;
  context?: Record<string, unknown>;
}

export function useFeedbackMutation() {
  const api = useApiClient();
  return useMutation({
    mutationFn: async (payload: FeedbackPayload) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST('/api/v1/feedback', {
        body: { message: payload.message, context: payload.context ?? {} },
      });
      if (res.error) throw new Error('Failed to submit feedback');
      return res.data;
    },
  });
}
