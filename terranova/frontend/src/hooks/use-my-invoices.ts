'use client';

import { useQuery } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export type InvoiceStatus = 'draft' | 'sent' | 'paid' | 'void';

/** Customer-facing invoice shape (subset of the backend InvoiceRead). */
export interface MyInvoice {
  id: number;
  number: string;
  organization_id: string;
  quote_id: number | null;
  status: InvoiceStatus;
  amount_total_usd: string;
  issued_at: string | null;
  due_at: string | null;
  paid_at: string | null;
  created_at: string;
}

/** Invoices for the customer's org (GET /invoices/mine). */
export function useMyInvoicesQuery() {
  const api = useApiClient();
  return useQuery({
    queryKey: ['my-invoices'],
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/invoices/mine');
      if (res.error) throw new Error('Failed to load invoices');
      return (res.data as { items: MyInvoice[] }).items;
    },
  });
}
