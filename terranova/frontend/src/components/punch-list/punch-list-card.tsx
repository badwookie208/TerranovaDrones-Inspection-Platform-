'use client';

import { useState } from 'react';
import { FileSpreadsheet, FileText } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { API_BASE_URL } from '@/lib/api';
import { useAppAuth } from '@/lib/auth';

/**
 * EPC punch-list downloads (CSV + branded PDF) for an inspection. Bearer-auth'd
 * fetch → blob → download (an `<a href>` can't carry the token). Featured on
 * post-commissioning inspections, but available on any inspection.
 */
export function PunchListCard({
  inspectionId,
  featured = false,
}: {
  inspectionId: string;
  featured?: boolean;
}) {
  const { getToken } = useAppAuth();
  const [busy, setBusy] = useState<null | 'csv' | 'pdf'>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleDownload(format: 'csv' | 'pdf') {
    setBusy(format);
    setError(null);
    try {
      const token = await getToken();
      const res = await fetch(
        `${API_BASE_URL}/api/v1/inspections/${inspectionId}/punch-list.${format}`,
        { headers: token ? { Authorization: `Bearer ${token}` } : {} },
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `punch-list.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch {
      setError("We couldn't download the punch list. Please try again.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card className={featured ? 'border-primary/50' : undefined}>
      <CardHeader>
        <CardTitle className="text-lg">EPC Punch List</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-muted-foreground">
          Per-defect remediation list for the EPC — CSV to import into their
          tracker, or a branded PDF to hand off.
        </p>
        <div className="flex gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={busy !== null}
            onClick={() => handleDownload('csv')}
            data-testid="download-punch-csv"
          >
            <FileSpreadsheet className="h-4 w-4" />
            {busy === 'csv' ? 'Downloading…' : 'CSV'}
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={busy !== null}
            onClick={() => handleDownload('pdf')}
            data-testid="download-punch-pdf"
          >
            <FileText className="h-4 w-4" />
            {busy === 'pdf' ? 'Downloading…' : 'PDF'}
          </Button>
        </div>
        {error ? (
          <p className="text-xs text-destructive" data-testid="punch-error">
            {error}
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
