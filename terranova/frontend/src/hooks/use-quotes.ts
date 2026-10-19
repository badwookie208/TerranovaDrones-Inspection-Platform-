'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

// Quote shapes mirror QuoteRead from the backend. We could pull these
// from openapi-fetch's generated types, but spelling them out keeps the
// form code legible and decouples from openapi-fetch's deeply-nested
// path-template generics.

export type QuoteStatus = 'draft' | 'sent' | 'accepted' | 'declined' | 'expired';
export type Vertical = 'solar' | 'substation';

export interface SolarQuoteInputs {
  vertical: 'solar';
  /** Tier: full census (default) or the thermal-screening findings list — mirrors app/schemas/quote.py (2026-10-19). */
  service?: 'census' | 'screening';
  // Formula drivers
  mw: number;
  inspections_per_year: number;
  travel_distance_miles: number;
  // Descriptive
  years?: number;
  acreage?: number | null;
  panel_count?: number | null;
  array_type?: 'tracker' | 'fixed' | null;
  vendor_mix?: 'single' | 'multi' | null;
}

export interface SubstationQuoteInputs {
  vertical: 'substation';
  substations: number;
  inspections_per_year: number;
  travel_distance_miles: number;
  years?: number;
  bay_count?: number | null;
  voltage_class?: 'mv' | 'hv' | 'ehv' | null;
  nerc_cip_scope?: 'none' | 'ceii' | 'bcsi' | null;
}

export type QuoteInputs = SolarQuoteInputs | SubstationQuoteInputs;

export interface QuoteLineItemCreate {
  label: string;
  amount_usd: string; // Decimal serialized
}

export interface QuoteLineItem {
  id: number;
  position: number;
  label: string;
  amount_usd: string;
  created_at: string;
}

export interface QuoteCreatePayload {
  customer_name: string;
  customer_email: string;
  customer_company?: string | null;
  customer_location: string;
  inputs: QuoteInputs;
  line_items?: QuoteLineItemCreate[];
  total_amount_usd?: string | null;
  expires_in_days?: number | null;
  notes?: string | null;
}

export interface Quote {
  id: number;
  created_at: string;
  updated_at: string;
  created_by: string | null;
  customer_name: string;
  customer_email: string;
  customer_company: string | null;
  customer_location: string;
  vertical: string;
  inputs: Record<string, unknown>;
  tier_base_amount_usd: string;
  total_amount_usd: string;
  status: string;
  expires_at: string;
  pdf_s3_key: string | null;
  notes: string | null;
  line_items: QuoteLineItem[];
}

// 403 from any admin-only quote endpoint — caught by the page renderer
// to swap in a role-gated message (matches use-audit-log's pattern).
export class QuoteForbiddenError extends Error {
  constructor() {
    super('Admin access required for quotes.');
    this.name = 'QuoteForbiddenError';
  }
}

/**
 * Price a set of quote inputs by asking the BACKEND, which is the only place
 * the pricing model exists.
 *
 * 🔴 WHY THIS REPLACED A LOCAL FORMULA. The new-quote form used to compute the
 * tier base in TypeScript from its own copy of the pricing formulas. #603
 * repriced utility-scale solar to marginal per-MW brackets and updated the
 * engine and the public /pricing page; this copy was missed. The result was a
 * rep seeing $1,200 on a 250 MW quote the backend bills at $17,050 — 14x — and
 * a form still carrying the NON-MONOTONIC curve #603 had removed (9.9 MW
 * quoted $2,800 while 10.1 MW quoted $2,200).
 *
 * ⭐ Re-copying today's formula into TypeScript would rebuild the same trap
 * with fresher numbers. There is one implementation; this reads it.
 *
 * ⚠️ There is deliberately NO local fallback. If the price cannot be fetched
 * the form must say so and refuse to show a figure — a plausible-looking wrong
 * price is exactly the failure being fixed here.
 */
export function useQuotePricingPreviewQuery(inputs: QuoteInputs | null) {
  const api = useApiClient();
  return useQuery({
    // Keyed on the inputs themselves, so TanStack caches per distinct set and
    // re-selecting an earlier configuration costs no request.
    queryKey: ['quotes', 'preview', inputs],
    enabled: inputs !== null,
    queryFn: async (): Promise<string> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST('/api/v1/quotes/preview', {
        body: { inputs },
      });
      if (res.error) {
        if (res.response?.status === 403) throw new QuoteForbiddenError();
        throw new Error('Failed to price these inputs');
      }
      return (res.data as { tier_base_amount_usd: string }).tier_base_amount_usd;
    },
    // The tier base is a pure function of the inputs, so a cached answer for
    // the same inputs cannot go stale within a session.
    staleTime: Infinity,
  });
}

export function useCreateQuoteMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (payload: QuoteCreatePayload): Promise<Quote> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST('/api/v1/quotes', { body: payload });
      if (res.error) {
        if (res.response?.status === 403) throw new QuoteForbiddenError();
        throw new Error('Failed to create quote');
      }
      return res.data as Quote;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['quotes'] });
    },
  });
}

export interface QuoteList {
  items: Quote[];
  total: number;
}

export interface QuotesListFilters {
  status?: QuoteStatus | null;
  limit?: number;
  offset?: number;
}

export function useQuotesListQuery(filters: QuotesListFilters = {}) {
  const api = useApiClient();
  const { status, limit = 100, offset = 0 } = filters;
  return useQuery({
    queryKey: ['quotes', 'list', { status, limit, offset }],
    queryFn: async (): Promise<QuoteList> => {
      const query: Record<string, string | number> = { limit, offset };
      if (status) query.status = status;
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/quotes', {
        params: { query },
      });
      if (res.error) {
        if (res.response?.status === 403) throw new QuoteForbiddenError();
        throw new Error('Failed to load quotes');
      }
      return res.data as QuoteList;
    },
  });
}

export interface QuoteUpdatePayload {
  status?: QuoteStatus;
  line_items?: QuoteLineItemCreate[];
  total_amount_usd?: string | null;
  notes?: string | null;
}

export function useUpdateQuoteMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({
      quoteId,
      payload,
    }: {
      quoteId: number;
      payload: QuoteUpdatePayload;
    }): Promise<Quote> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).PATCH('/api/v1/quotes/{quote_id}', {
        params: { path: { quote_id: quoteId } },
        body: payload,
      });
      if (res.error) {
        if (res.response?.status === 403) throw new QuoteForbiddenError();
        if (res.response?.status === 404) throw new Error('Quote not found');
        throw new Error('Failed to update quote');
      }
      return res.data as Quote;
    },
    onSuccess: (_quote, { quoteId }) => {
      qc.invalidateQueries({ queryKey: ['quotes'] });
      qc.invalidateQueries({ queryKey: ['quotes', 'detail', quoteId] });
    },
  });
}

export function useQuoteDetail(quoteId: number | null) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['quotes', 'detail', quoteId],
    enabled: quoteId !== null,
    queryFn: async (): Promise<Quote> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/quotes/{quote_id}', {
        params: { path: { quote_id: quoteId } },
      });
      if (res.error) {
        if (res.response?.status === 403) throw new QuoteForbiddenError();
        if (res.response?.status === 404) throw new Error('Quote not found');
        throw new Error('Failed to load quote');
      }
      return res.data as Quote;
    },
  });
}

// Quick-add line-item templates — mirror app/services/pricing.py::QUICK_ADD_TEMPLATES.
// Drift-guard: backend test_pricing.py pins the labels on the backend side; if
// these diverge a user-facing surface lies about what the form will insert.
export const QUICK_ADD_TEMPLATES: Record<Vertical, string[]> = {
  solar: [
    'Special payload (UV / multispectral / LIDAR)',
    'Drone-mounted EL inspection',
    'Vegetation encroachment overlay',
    'Same-day initial findings',
    'Multi-year discount',
    'Expedited turnaround',
  ],
  substation: [
    'NERC CIP compliance overhead',
    'UV corona inspection',
    'HV / EHV voltage premium',
    'Per-bay multiplier',
    'Multi-year discount',
    'Expedited turnaround',
  ],
};
