'use client';

import { useQuery } from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

/**
 * The documents hub feed (GET /api/v1/documents) — a normalized union of every
 * downloadable customer PDF (reports, invoices, quotes, punch lists). The whole
 * list is fetched once and filtered client-side by kind. `download_kind` tells
 * the UI how to fetch each: `object_url` = a stored object-store URL (resolve
 * via toPublicUrl), `api_pdf` = a render-on-demand /api route (bearer blob
 * fetch). See docs/scoping/documents-hub-2026-07-12.md.
 */
export type DocumentKind = 'report' | 'invoice' | 'quote' | 'punch_list';
export type DownloadKind = 'object_url' | 'api_pdf';

export interface DocumentRow {
  kind: DocumentKind;
  title: string;
  date: string;
  site_id: string | null;
  site_name: string | null;
  inspection_id: string | null;
  status: string | null;
  version: number | null;
  download_url: string;
  download_kind: DownloadKind;
}

export interface DocumentList {
  items: DocumentRow[];
  total: number;
}

export function useDocumentsQuery() {
  const api = useApiClient();
  return useQuery({
    queryKey: ['documents', 'all'],
    queryFn: async (): Promise<DocumentList> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/documents');
      if (res.error) throw new Error('Failed to load documents');
      return res.data as DocumentList;
    },
  });
}
