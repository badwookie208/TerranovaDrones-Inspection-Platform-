'use client';

import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import { useApiClient } from '@/lib/api';

export interface ReportRead {
  id: string;
  inspection_id: string;
  version: number;
  pdf_url: string;
  generated_by: string | null;
  template_version: string | null;
  created_at: string;
  updated_at: string;
}

export function useInspectionReportsQuery(inspectionId: string | undefined) {
  const api = useApiClient();
  return useQuery({
    queryKey: ['reports', 'by-inspection', inspectionId],
    enabled: !!inspectionId,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(
        `/api/v1/inspections/${inspectionId}/reports`,
      );
      if (res.error) throw new Error('Failed to load reports');
      return res.data as ReportRead[];
    },
  });
}

export function useGenerateReportMutation(inspectionId: string | undefined) {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (): Promise<ReportRead> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST(
        `/api/v1/inspections/${inspectionId}/reports`,
      );
      if (res.error) throw new Error('Failed to generate report');
      return res.data as ReportRead;
    },
    onSuccess: () => {
      qc.invalidateQueries({
        queryKey: ['reports', 'by-inspection', inspectionId],
      });
    },
  });
}

export interface InspectionItem {
  id: string;
  site_id: string;
  inspection_date: string;
  status: string;
  drone_model: string | null;
  pilot_name: string | null;
}

export function useAllInspectionsQuery() {
  const api = useApiClient();
  return useQuery({
    queryKey: ['inspections', 'all'],
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET('/api/v1/inspections', {
        params: { query: { page: 1, page_size: 100 } },
      });
      if (res.error) throw new Error('Failed to load inspections');
      return (res.data as { items: InspectionItem[] }).items;
    },
  });
}
