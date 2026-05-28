'use client';

import * as DialogPrimitive from '@radix-ui/react-dialog';
import { Download, X } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { toPublicUrl } from '@/lib/storage-url';
import { cn } from '@/lib/utils';
import type { ReportRead } from '@/hooks/use-reports';

interface Props {
  report: ReportRead | null;
  onClose: () => void;
}

export function ReportPreviewModal({ report, onClose }: Props) {
  const publicUrl = toPublicUrl(report?.pdf_url);

  return (
    <DialogPrimitive.Root open={!!report} onOpenChange={(v) => !v && onClose()}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0" />
        <DialogPrimitive.Content
          className={cn(
            'fixed left-[50%] top-[50%] z-50 grid w-[92vw] h-[92vh] max-w-6xl translate-x-[-50%] translate-y-[-50%]',
            'rounded-lg border border-border bg-background shadow-lg',
            'grid-rows-[auto_1fr]',
          )}
        >
          <header className="flex items-center justify-between border-b border-border px-4 py-3">
            <div>
              <DialogPrimitive.Title className="text-sm font-semibold">
                Report preview
              </DialogPrimitive.Title>
              <DialogPrimitive.Description className="text-xs text-muted-foreground">
                {report ? `Version ${report.version}` : ''}
              </DialogPrimitive.Description>
            </div>
            <div className="flex items-center gap-2">
              {publicUrl ? (
                <Button asChild size="sm" variant="outline">
                  <a href={publicUrl} download target="_blank" rel="noopener noreferrer">
                    <Download className="h-4 w-4" />
                    Download
                  </a>
                </Button>
              ) : null}
              <DialogPrimitive.Close asChild>
                <Button size="icon" variant="ghost" aria-label="Close">
                  <X className="h-4 w-4" />
                </Button>
              </DialogPrimitive.Close>
            </div>
          </header>

          <div className="overflow-hidden">
            {publicUrl ? (
              <iframe
                title="Report PDF"
                src={publicUrl}
                className="h-full w-full"
              />
            ) : (
              <div className="flex h-full items-center justify-center p-12 text-center text-sm text-muted-foreground">
                <div className="max-w-md space-y-2">
                  <p className="font-medium">PDF can&apos;t be embedded.</p>
                  <p className="text-xs">
                    Backend storage URL is{' '}
                    <code className="break-all">{report?.pdf_url}</code>. In
                    dev, set <code>NEXT_PUBLIC_S3_PUBLIC_URL</code> to your
                    MinIO host so the iframe can load it (default is{' '}
                    <code>http://localhost:9000</code>).
                  </p>
                </div>
              </div>
            )}
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
