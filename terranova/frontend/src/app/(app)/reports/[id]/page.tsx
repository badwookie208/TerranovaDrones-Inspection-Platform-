'use client';

import Link from 'next/link';
import { useParams } from 'next/navigation';
import { ArrowLeft, Download, ExternalLink } from 'lucide-react';

import { PageShell } from '@/components/page-shell';
import { Button } from '@/components/ui/button';
import { useReportByIdQuery } from '@/hooks/use-inspections';
import { toPublicUrl } from '@/lib/storage-url';

/**
 * Fallback rendered when the report's public URL can't be resolved
 * (NEXT_PUBLIC_S3_PUBLIC_URL is unset). In development we surface the
 * exact missing env var + the backend storage URL so a developer
 * setting up locally can diagnose. In production we show a plain
 * "contact your inspection coordinator" message — a real customer
 * hitting the missing-env-var hint wouldn't know what to do with it.
 * Resolved 2026-06-14 frontend newcomer polish: pre-polish, both
 * audiences saw the same developer-facing message.
 */
function ReportEmbedFallback({ pdfUrl }: { pdfUrl: string | null }) {
  const isDev = process.env.NODE_ENV !== 'production';
  return (
    <div className="flex h-full items-center justify-center p-12 text-center text-sm text-muted-foreground">
      <div className="max-w-md space-y-2">
        <p className="font-medium">
          Report can&apos;t be embedded in this view.
        </p>
        {isDev ? (
          <p className="text-xs">
            Backend storage URL is{' '}
            <code className="break-all">{pdfUrl}</code>. Set{' '}
            <code>NEXT_PUBLIC_S3_PUBLIC_URL</code> in your env so the
            browser can fetch the object (default is{' '}
            <code>http://localhost:9000</code> for the local MinIO).
          </p>
        ) : (
          <p className="text-xs">
            Please contact your inspection coordinator to obtain a copy
            of this report. Use the Download button above if it&apos;s
            available, or reach out via the support email on your
            delivery notification.
          </p>
        )}
      </div>
    </div>
  );
}

export default function ReportDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { data: report, isLoading, error } = useReportByIdQuery(id);

  const publicUrl = toPublicUrl(report?.pdf_url);

  if (isLoading) {
    return (
      <PageShell>
        <div className="h-12 animate-pulse rounded bg-muted" />
      </PageShell>
    );
  }
  if (error || !report) {
    return (
      <PageShell>
        <div className="rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">
          Report not found or couldn&apos;t be loaded.
        </div>
      </PageShell>
    );
  }

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between gap-3 border-b border-border bg-card px-4 py-3">
        <div className="flex items-center gap-2 min-w-0">
          <Button asChild variant="ghost" size="icon" className="h-9 w-9">
            <Link href="/reports" aria-label="Back to reports">
              <ArrowLeft className="h-4 w-4" />
            </Link>
          </Button>
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold">
              Report · Version {report.version}
            </p>
            <p className="text-[11px] text-muted-foreground">
              {new Date(report.created_at).toLocaleString()}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button asChild variant="outline" size="sm">
            <Link
              href={`/inspections/${report.inspection_id}`}
              aria-label="Open the parent inspection"
            >
              Open inspection
              <ExternalLink className="h-3 w-3" />
            </Link>
          </Button>
          {publicUrl ? (
            <Button asChild size="sm">
              <a
                href={publicUrl}
                download
                target="_blank"
                rel="noopener noreferrer"
              >
                <Download className="h-4 w-4" />
                Download PDF
              </a>
            </Button>
          ) : null}
        </div>
      </header>

      <div className="flex-1 overflow-hidden">
        {publicUrl ? (
          <iframe
            title={`Report v${report.version}`}
            src={publicUrl}
            className="h-full w-full bg-muted/20"
          />
        ) : (
          <ReportEmbedFallback pdfUrl={report.pdf_url} />
        )}
      </div>
    </div>
  );
}
