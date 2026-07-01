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

// Terminal states — polling stops here. Kept in sync with
// backend/app/schemas/report_job.ReportJobStatus.
export type ReportJobStatus =
  | 'pending'
  | 'claimed'
  | 'rendering'
  | 'completed'
  | 'failed';

export interface ReportJobEnqueueResponse {
  job_id: number;
  status: ReportJobStatus;
}

export interface ReportJobRead {
  id: number;
  inspection_id: string;
  status: ReportJobStatus;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  error_message: string | null;
  report_id: string | null;
  attempt_count: number;
  requested_by: string | null;
}

const REPORT_JOB_POLL_MS = 5000;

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

// Enqueue an async PDF render. Returns { job_id, status } from a
// 202 Accepted. Caller stores the job_id (currently in a URL query
// param) and passes it to useReportJobStatusQuery for polling.
export function useEnqueueReportJobMutation(inspectionId: string | undefined) {
  const api = useApiClient();
  return useMutation({
    mutationFn: async (): Promise<ReportJobEnqueueResponse> => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).POST(
        `/api/v1/inspections/${inspectionId}/reports/jobs`,
      );
      if (res.error) throw new Error('Failed to enqueue report job');
      return res.data as ReportJobEnqueueResponse;
    },
  });
}

// Poll a report job until it reaches a terminal state. Refetches every
// 5s while status is pending / claimed / rendering; stops on completed
// or failed. Callers handle invalidation + URL cleanup — the reports
// page has N cards that all read the same active jobId; centralizing
// invalidation here would fire it N times for the wrong inspections.
export function useReportJobStatusQuery(jobId: number | null) {
  const api = useApiClient();
  return useQuery<ReportJobRead>({
    queryKey: ['report-jobs', jobId],
    enabled: jobId !== null,
    queryFn: async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).GET(`/api/v1/reports/jobs/${jobId}`);
      if (res.error) throw new Error('Failed to load report job');
      return res.data as ReportJobRead;
    },
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      if (!status) return REPORT_JOB_POLL_MS;
      if (status === 'completed' || status === 'failed') return false;
      return REPORT_JOB_POLL_MS;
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
