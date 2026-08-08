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
        // The API returns app/middleware/errors.py's envelope,
        // `{ error: { code, message, details } }` — NOT FastAPI's bare
        // `detail`. Reading `.detail` always missed and fell through to the
        // generic string, so the 409 that names which invoice already exists
        // ("Quote 12 is already invoiced as INV-00042 … Void that invoice to
        // reissue.") never reached the operator. `.detail` is kept as a
        // fallback for any endpoint that still returns the bare shape.
        const err = res.error as {
          error?: { message?: string };
          detail?: unknown;
        };
        const message = err?.error?.message ?? err?.detail;
        throw new Error(
          typeof message === 'string' ? message : 'Failed to generate invoice',
        );
      }
      return res.data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin-invoices'] }),
  });
}
