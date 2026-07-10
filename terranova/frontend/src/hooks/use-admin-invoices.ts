'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export type InvoiceStatus = 'draft' | 'sent' | 'paid' | 'void';

export interface AdminInvoice {
  id: number;
  number: string;
  organization_id: string;
  organization_name: string | null;
  quote_id: number | null;
  status: InvoiceStatus;
  amount_total_usd: string;
  issued_at: string | null;
  due_at: string | null;
  paid_at: string | null;
  created_at: string;
}

/** All invoices across orgs (staff, GET /invoices). */
export function useAdminInvoicesQuery() {
  const api = useApiClient();
  return useQuery({
    queryKey: ['admin-invoices'],
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/invoices');
      if (res.error) throw new Error('Failed to load invoices');
      return (res.data as { items: AdminInvoice[] }).items;
    },
  });
}

/** Staff status transition (PATCH /invoices/{id}). */
export function useUpdateInvoiceStatusMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: { id: number; status: InvoiceStatus }) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).PATCH(`/api/v1/invoices/${input.id}`, {
        body: { status: input.status },
      });
      if (res.error) throw new Error('Failed to update invoice');
      return res.data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin-invoices'] }),
  });
}

/** Generate an invoice from an accepted quote (POST /invoices/from-quote/{id}). */
export function useGenerateInvoiceFromQuoteMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (quoteId: number) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST(
        `/api/v1/invoices/from-quote/${quoteId}`,
      );
      if (res.error) {
        const detail =
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          (res.error as any)?.detail ?? 'Failed to generate invoice';
        throw new Error(
          typeof detail === 'string' ? detail : 'Failed to generate invoice',
        );
      }
      return res.data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin-invoices'] }),
  });
}
