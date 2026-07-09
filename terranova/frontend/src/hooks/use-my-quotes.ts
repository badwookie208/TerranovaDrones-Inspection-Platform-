'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export type QuoteStatus =
  | 'draft'
  | 'sent'
  | 'accepted'
  | 'declined'
  | 'expired';

/** Customer-facing quote shape (subset of the backend QuoteRead). */
export interface MyQuote {
  id: number;
  customer_name: string;
  customer_company: string | null;
  vertical: string;
  total_amount_usd: string;
  status: QuoteStatus;
  expires_at: string;
  organization_id: string | null;
  accepted_at: string | null;
  signature_name: string | null;
  created_at: string;
}

/** Quotes attached to the customer's org (GET /quotes/mine). */
export function useMyQuotesQuery() {
  const api = useApiClient();
  return useQuery({
    queryKey: ['my-quotes'],
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/quotes/mine');
      if (res.error) throw new Error('Failed to load quotes');
      return (res.data as { items: MyQuote[] }).items;
    },
  });
}

/** Accept + e-sign a quote (POST /quotes/mine/{id}/accept). */
export function useAcceptQuoteMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: { quoteId: number; signatureName: string }) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST(
        `/api/v1/quotes/mine/${input.quoteId}/accept`,
        { body: { signature_name: input.signatureName } },
      );
      if (res.error) {
        const detail =
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          (res.error as any)?.detail ?? 'Failed to accept quote';
        throw new Error(
          typeof detail === 'string' ? detail : 'Failed to accept quote',
        );
      }
      return res.data as MyQuote;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['my-quotes'] }),
  });
}
