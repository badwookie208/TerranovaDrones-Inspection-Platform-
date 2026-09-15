'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';

import { useApiClient } from '@/lib/api';
import { confirmConsequence, type FieldAssessmentReview } from '@/lib/field-assessment';

import type { DefectRead } from './use-site-detail';

/** Prefix shared by the list and the count, so one invalidation refreshes both. */
export const PENDING_FIELD_ASSESSMENTS_KEY = ['defects', 'pending-field-assessment'] as const;

/**
 * 🔴 CHECK THE ANSWER, NOT THE STATUS CODE. FastAPI ignores an unknown query
 * parameter, so a backend that predates #863 answers this request with a 200
 * and EVERY visible defect — the badge would show the org's total and the
 * queue would offer Confirm on findings nobody flagged. The backend and the
 * frontend deploy separately, and a failed backend deploy once sat invisible
 * for seven days. A row the server plainly did not filter is a refusal here.
 */
function assertFiltered(items: DefectRead[]): void {
  const unfiltered = items.find(
    (d) => d.field_assessment == null || d.field_assessment_review != null,
  );
  if (unfiltered) {
    throw new Error(
      'The server returned findings that were not awaiting review — the backend does not know this filter yet.',
    );
  }
}

async function fetchPending(
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  api: any,
  pageSize: number,
): Promise<{ items: DefectRead[]; total: number }> {
  const res = await api.GET('/api/v1/defects', {
    params: { query: { pending_field_assessment: true, page: 1, page_size: pageSize } },
  });
  if (res.error) throw new Error('Failed to load the field review queue');
  const data = res.data as { items: DefectRead[]; total: number };
  assertFiltered(data.items);
  return data;
}

/** Every finding a technician has flagged that the office has not answered
 * (`GET /defects?pending_field_assessment=true`). One page of 200 is the
 * backend's cap; a longer queue is reported by `total` and the page says so
 * rather than pretending the list is complete. */
export function usePendingFieldAssessmentsQuery(enabled: boolean) {
  const api = useApiClient();
  return useQuery({
    queryKey: [...PENDING_FIELD_ASSESSMENTS_KEY, 'list'],
    enabled,
    queryFn: () => fetchPending(api, 200),
  });
}

/** Just the number, for the nav badge — one row's worth of bytes rather than
 * two hundred, because this is polled from every page an office user has
 * open. Polled at all because nothing else tells the office a flag exists:
 * there is no staff notification kind and the platform sends no email. */
export function usePendingFieldAssessmentsCountQuery(enabled: boolean) {
  const api = useApiClient();
  return useQuery({
    queryKey: [...PENDING_FIELD_ASSESSMENTS_KEY, 'count'],
    enabled,
    refetchInterval: 60_000,
    queryFn: async () => (await fetchPending(api, 1)).total,
  });
}

/** The server's sentence for a refused write, if it sent one. The backend's
 * envelope is `{error: {code, message}}`, and every 409 in the assessment
 * contract carries a sentence written for a person. */
function serverMessage(err: unknown, fallback: string): string {
  const msg = (err as { error?: { message?: unknown } } | null)?.error?.message;
  return typeof msg === 'string' && msg.trim() ? msg : fallback;
}

export type FieldAssessmentWrite =
  /** Confirm or reject the technician's proposal. Confirming moves the status
   * server-side (not a defect / duplicate → dismissed; needs revisit → work
   * ordered); the body carries no status of its own — the server refuses one. */
  | { field_assessment_review: FieldAssessmentReview }
  /** Clear the proposal (and its review) so the technician can flag again. */
  | { field_assessment: null };

function savedMessage(body: FieldAssessmentWrite, row: DefectRead): string {
  if ('field_assessment' in body) return 'Cleared — the technician can flag it again';
  return body.field_assessment_review === 'confirmed'
    ? `Confirmed — finding moved to ${confirmConsequence(row.field_assessment)}`
    : 'Rejected — the finding stands';
}

/**
 * Direct, not queued: a second signature should either land or fail in front
 * of the person signing. The offline queue's silent replay is right for a
 * technician's resolve mid-roof and wrong for an office decision.
 *
 * Toasts and invalidation live HERE, at hook level, not in per-call
 * callbacks: react-query drops per-call callbacks when the component that
 * called `mutate` unmounts first, and "Open the finding" is one click away
 * from every Confirm button. A 409 must reach someone.
 */
export function useFieldAssessmentWriteMutation() {
  const api = useApiClient();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ defectId, body }: { defectId: string; body: FieldAssessmentWrite }) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const res = await (api as any).PATCH(`/api/v1/defects/${defectId}`, { body });
      if (res.error) {
        throw new Error(serverMessage(res.error, 'The office decision could not be saved.'));
      }
      const row = res.data as DefectRead;
      // 🔴 A 200 from a backend that ignores the field is not a decision.
      // `DefectUpdate` does not forbid unknown fields, so an older backend
      // would swallow the review and return the untouched row with a 200.
      const landed =
        'field_assessment' in body
          ? row.field_assessment == null
          : row.field_assessment_review === body.field_assessment_review;
      if (!landed) {
        throw new Error(
          'The server accepted the request but did not record the decision — the backend does not know this field yet.',
        );
      }
      return row;
    },
    onSuccess: (row, variables) => {
      toast.success(savedMessage(variables.body, row));
    },
    onError: (e) => {
      toast.error((e as Error).message);
    },
    onSettled: (_row, _err, variables) => {
      // On success the row changed; on a 409 a colleague already answered and
      // the row changed under us. Either way the queue and the card must show
      // the server's state, not a stale "Awaiting the office" with live buttons.
      qc.invalidateQueries({ queryKey: ['defect', variables.defectId] });
      qc.invalidateQueries({ queryKey: PENDING_FIELD_ASSESSMENTS_KEY });
      qc.invalidateQueries({ queryKey: ['defects', 'by-site'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
  });
}
