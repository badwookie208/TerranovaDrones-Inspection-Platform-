'use client';

import { Download, Eye, FileText, RefreshCw } from 'lucide-react';
import { toast } from 'sonner';
import { useState } from 'react';

import { ReportPreviewModal } from '@/components/reports/report-preview-modal';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import {
  useGenerateReportMutation,
  useInspectionReportsQuery,
  type InspectionItem,
  type ReportRead,
} from '@/hooks/use-reports';
import { track } from '@/lib/analytics';
import { toPublicUrl } from '@/lib/storage-url';
import { formatDate } from '@/lib/utils';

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

export function InspectionReportsCard({ inspection }: { inspection: InspectionItem }) {
  const { data: reports = [], isLoading } = useInspectionReportsQuery(inspection.id);
  const generate = useGenerateReportMutation(inspection.id);
  const [previewing, setPreviewing] = useState<ReportRead | null>(null);

  const handleGenerate = () => {
    generate.mutate(undefined, {
      onSuccess: (r) => {
        track('report_generated', {
          inspection_id: inspection.id,
          version: r.version,
        });
        toast.success(`Report v${r.version} generated for inspection`);
      },
      onError: (e) => toast.error((e as Error).message),
    });
  };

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
            disabled={generate.isPending}
          >
            <RefreshCw className={generate.isPending ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} />
            {reports.length === 0 ? 'Generate report' : 'Regenerate'}
          </Button>
        </CardHeader>

        <CardContent>
          {isLoading ? (
            <div className="h-12 animate-pulse rounded bg-muted" />
          ) : reports.length === 0 ? (
            <p className="text-xs italic text-muted-foreground">
              No reports generated yet for this inspection.
            </p>
          ) : (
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
          )}
        </CardContent>
      </Card>

      <ReportPreviewModal report={previewing} onClose={() => setPreviewing(null)} />
    </>
  );
}
