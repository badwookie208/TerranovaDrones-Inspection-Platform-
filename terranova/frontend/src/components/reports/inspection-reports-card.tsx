'use client';

import { AlertTriangle, Download, Eye, FileText, Loader2, RefreshCw } from 'lucide-react';
import { toast } from 'sonner';
import { useEffect, useState } from 'react';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { useQueryClient } from '@tanstack/react-query';

import { ReportPreviewModal } from '@/components/reports/report-preview-modal';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import {
  useEnqueueReportJobMutation,
  useInspectionReportsQuery,
  useReportJobStatusQuery,
  type InspectionItem,
  type ReportJobRead,
  type ReportRead,
} from '@/hooks/use-reports';
import { track } from '@/lib/analytics';
import { toPublicUrl } from '@/lib/storage-url';
import { formatDate } from '@/lib/utils';

const JOB_QUERY_PARAM = 'job';

function formatDateTime(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

// Ranks pending / claimed / rendering as "in progress" for a single
// customer-facing message. Terminal states (completed / failed) render
// their own UI paths.
function isInProgress(job: ReportJobRead | undefined): boolean {
  if (!job) return false;
  return (
    job.status === 'pending' ||
    job.status === 'claimed' ||
    job.status === 'rendering'
  );
}

export function InspectionReportsCard({ inspection }: { inspection: InspectionItem }) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const qc = useQueryClient();

  // The URL carries one active jobId at a time (?job=<id>). Each card
  // reads it and only renders in-progress / failed UI if the job's
  // inspection_id matches its own — other cards ignore it. TanStack's
  // query cache shares the underlying HTTP poll across cards, so only
  // one network request fires per poll interval regardless of card
  // count.
  const rawJob = searchParams.get(JOB_QUERY_PARAM);
  const activeJobId = rawJob && /^\d+$/.test(rawJob) ? Number(rawJob) : null;

  const { data: reports = [], isLoading } = useInspectionReportsQuery(inspection.id);
  const enqueue = useEnqueueReportJobMutation(inspection.id);
  const { data: activeJob } = useReportJobStatusQuery(activeJobId);
  const [previewing, setPreviewing] = useState<ReportRead | null>(null);

  const isMyActiveJob = activeJob?.inspection_id === inspection.id;
  const showProgress = isMyActiveJob && isInProgress(activeJob);
  const showFailure = isMyActiveJob && activeJob?.status === 'failed';

  const clearJobParam = () => {
    const next = new URLSearchParams(searchParams.toString());
    next.delete(JOB_QUERY_PARAM);
    const qs = next.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };

  const setJobParam = (jobId: number) => {
    const next = new URLSearchParams(searchParams.toString());
    next.set(JOB_QUERY_PARAM, String(jobId));
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
  };

  // When our job completes, refresh the reports list + clear the URL
  // param so a hard refresh doesn't try to poll a done job.
  useEffect(() => {
    if (!isMyActiveJob || !activeJob) return;
    if (activeJob.status === 'completed') {
      qc.invalidateQueries({
        queryKey: ['reports', 'by-inspection', inspection.id],
      });
      track('report_generated', { inspection_id: inspection.id });
      toast.success('Report generated');
      clearJobParam();
    }
    // Failure UX handles clearing on retry; keep the URL param so a
    // refresh preserves the failed-state card.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isMyActiveJob, activeJob?.status]);

  const handleGenerate = () => {
    enqueue.mutate(undefined, {
      onSuccess: (r) => {
        setJobParam(r.job_id);
      },
      onError: (e) => toast.error((e as Error).message),
    });
  };

  const handleRetry = () => {
    clearJobParam();
    handleGenerate();
  };

  const isBusy = enqueue.isPending || showProgress;

  return (
    <>
      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-4 space-y-0 pb-3">
          <div>
            <CardTitle className="text-base">
              Inspection · {formatDate(inspection.inspection_date)}
            </CardTitle>
            <CardDescription className="text-xs">
              {inspection.drone_model ?? '—'} · {inspection.status.replace('_', ' ')}
            </CardDescription>
          </div>
          <Button
            size="sm"
            variant={reports.length === 0 ? 'default' : 'outline'}
            onClick={handleGenerate}
            disabled={isBusy}
          >
            <RefreshCw className={isBusy ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} />
            {isBusy
              ? 'Generating…'
              : reports.length === 0
                ? 'Generate report'
                : 'Regenerate'}
          </Button>
        </CardHeader>

        <CardContent>
          {showProgress && <ReportJobProgressBanner />}
          {showFailure && (
            <ReportJobFailureBanner
              error={activeJob?.error_message}
              onRetry={handleRetry}
            />
          )}

          {isLoading ? (
            <div className="h-12 animate-pulse rounded bg-muted" />
          ) : reports.length === 0 && !showProgress && !showFailure ? (
            <p className="text-xs italic text-muted-foreground">
              No reports generated yet for this inspection.
            </p>
          ) : reports.length > 0 ? (
            <ul className="divide-y divide-border/60" role="list">
              {reports.map((r) => {
                const publicUrl = toPublicUrl(r.pdf_url);
                return (
                  <li
                    key={r.id}
                    className="flex items-center justify-between gap-3 py-2"
                  >
                    <div className="flex min-w-0 items-center gap-3">
                      <FileText className="h-4 w-4 text-muted-foreground" />
                      <div className="min-w-0">
                        <p className="text-sm font-medium">
                          Version {r.version}
                        </p>
                        <p className="text-[11px] text-muted-foreground">
                          Generated {formatDateTime(r.created_at)}
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-1">
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => setPreviewing(r)}
                        aria-label="Preview report"
                      >
                        <Eye className="h-4 w-4" />
                        Preview
                      </Button>
                      <Button
                        asChild
                        size="sm"
                        variant="ghost"
                        disabled={!publicUrl}
                      >
                        <a
                          href={publicUrl ?? '#'}
                          download
                          target="_blank"
                          rel="noopener noreferrer"
                          aria-label="Download report"
                        >
                          <Download className="h-4 w-4" />
                          Download
                        </a>
                      </Button>
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : null}
        </CardContent>
      </Card>

      <ReportPreviewModal report={previewing} onClose={() => setPreviewing(null)} />
    </>
  );
}

function ReportJobProgressBanner() {
  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="report-job-progress"
      className="mb-3 flex items-center gap-3 rounded-md border border-primary/30 bg-primary/5 px-3 py-2"
    >
      <Loader2 className="h-4 w-4 shrink-0 animate-spin text-primary" />
      <div className="text-sm">
        <p className="font-medium text-primary">Generating report…</p>
        <p className="text-xs text-muted-foreground">
          Usually takes about 30 seconds. You can leave this page — it&apos;ll
          keep working in the background.
        </p>
      </div>
    </div>
  );
}

function ReportJobFailureBanner({
  error,
  onRetry,
}: {
  error: string | null | undefined;
  onRetry: () => void;
}) {
  const isDev = process.env.NODE_ENV !== 'production';
  // Prod hides the raw exception text — traceback in `error` is
  // developer-facing (matches the NODE_ENV gating pattern from #148 /
  // #156). Dev keeps the message for local debugging.
  const detail = isDev && error ? error.split('\n')[0] : null;
  return (
    <div
      role="alert"
      data-testid="report-job-failure"
      className="mb-3 flex items-start justify-between gap-3 rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-destructive" />
        <div className="text-sm">
          <p className="font-medium text-destructive">Report generation failed</p>
          <p className="text-xs text-muted-foreground">
            Something went wrong rendering this report. Retry, or contact
            your inspection coordinator if it keeps failing.
          </p>
          {detail && (
            <p className="mt-1 text-[11px] font-mono text-muted-foreground">
              {detail}
            </p>
          )}
        </div>
      </div>
      <Button size="sm" variant="outline" onClick={onRetry}>
        Retry
      </Button>
    </div>
  );
}
