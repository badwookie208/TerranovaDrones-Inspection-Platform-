'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { Download } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  QuoteForbiddenError,
  type Quote,
  useQuoteDetail,
} from '@/hooks/use-quotes';
import { API_BASE_URL } from '@/lib/api';
import { useAppAuth } from '@/lib/auth';

function formatUsd(amount: string | number): string {
  const n = typeof amount === 'string' ? parseFloat(amount) : amount;
  if (Number.isNaN(n)) return '—';
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(n);
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleString('en-US', {
    dateStyle: 'medium',
    timeStyle: 'short',
  });
}

const STATUS_VARIANTS: Record<string, 'default' | 'secondary' | 'destructive' | 'outline'> = {
  draft: 'secondary',
  sent: 'default',
  accepted: 'default',
  declined: 'destructive',
  expired: 'outline',
};

export default function QuoteDetailPage() {
  const params = useParams<{ id: string }>();
  const quoteId = parseInt(params?.id ?? '', 10);
  const { data: quote, isLoading, error } = useQuoteDetail(
    Number.isNaN(quoteId) ? null : quoteId,
  );

  if (isLoading) {
    return (
      <div className="container mx-auto max-w-4xl px-4 py-6" data-testid="quote-loading">
        <p className="text-sm text-muted-foreground">Loading quote…</p>
      </div>
    );
  }

  if (error) {
    if (error instanceof QuoteForbiddenError) {
      return (
        <div className="container mx-auto max-w-4xl px-4 py-6 space-y-3" data-testid="quote-forbidden">
          <h1 className="text-xl font-semibold">Admin access required</h1>
          <p className="text-sm text-muted-foreground">
            Quote details are restricted to admin users. Contact your inspection coordinator if you need access.
          </p>
        </div>
      );
    }
    return (
      <div className="container mx-auto max-w-4xl px-4 py-6 space-y-3" data-testid="quote-error">
        <h1 className="text-xl font-semibold">We couldn&apos;t load this quote</h1>
        <p className="text-sm text-muted-foreground">
          {process.env.NODE_ENV !== 'production'
            ? (error as Error).message
            : 'Please try again, or contact support if this persists.'}
        </p>
        <Link href="/admin/quotes/new" className="text-sm text-primary underline">
          Back to new quote
        </Link>
      </div>
    );
  }

  if (!quote) return null;

  return <QuoteDetailView quote={quote} />;
}

function QuoteDetailView({ quote }: { quote: Quote }) {
  const { getToken } = useAppAuth();
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  async function handleDownload() {
    setDownloading(true);
    setDownloadError(null);
    try {
      const token = await getToken();
      const res = await fetch(`${API_BASE_URL}/api/v1/quotes/${quote.id}/pdf`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error(`PDF download failed (HTTP ${res.status})`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `quote-${new Date(quote.created_at).getFullYear()}-${String(quote.id).padStart(4, '0')}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setDownloadError(
        process.env.NODE_ENV !== 'production'
          ? (err as Error).message
          : "We couldn't download the PDF. Please try again.",
      );
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className="container mx-auto max-w-4xl px-4 py-6 space-y-6" data-testid="quote-detail">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            Quote #{quote.id} — {quote.customer_name}
          </h1>
          <p className="text-sm text-muted-foreground">
            Created {formatDate(quote.created_at)} · Expires {formatDate(quote.expires_at)}
          </p>
        </div>
        <Badge variant={STATUS_VARIANTS[quote.status] ?? 'secondary'}>
          {quote.status}
        </Badge>
      </header>

      <Card>
        <CardHeader>
          <CardTitle>Customer</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-2 text-sm sm:grid-cols-2">
          <div>
            <span className="text-muted-foreground">Email:</span> {quote.customer_email}
          </div>
          {quote.customer_company && (
            <div>
              <span className="text-muted-foreground">Company:</span> {quote.customer_company}
            </div>
          )}
          <div>
            <span className="text-muted-foreground">Location:</span> {quote.customer_location}
          </div>
          <div>
            <span className="text-muted-foreground">Vertical:</span> {quote.vertical}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Site details</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-2 text-sm sm:grid-cols-2" data-testid="quote-inputs">
            {Object.entries(quote.inputs).map(([key, value]) => (
              <div key={key} className="flex justify-between gap-3">
                <dt className="text-muted-foreground">{key}</dt>
                <dd>{value === null || value === '' ? '—' : String(value)}</dd>
              </div>
            ))}
          </dl>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Total</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <div className="flex justify-between">
            <span className="text-muted-foreground">Tier base</span>
            <span data-testid="detail-tier-base">{formatUsd(quote.tier_base_amount_usd)}</span>
          </div>
          {quote.line_items.length > 0 && (
            <div className="space-y-1" data-testid="detail-line-items">
              {quote.line_items.map((it) => (
                <div key={it.id} className="flex justify-between pl-3">
                  <span className="text-muted-foreground">{it.label}</span>
                  <span>{formatUsd(it.amount_usd)}</span>
                </div>
              ))}
            </div>
          )}
          <div className="flex justify-between border-t pt-2 text-base font-semibold">
            <span>Effective total</span>
            <span data-testid="detail-total">{formatUsd(quote.total_amount_usd)}</span>
          </div>
        </CardContent>
      </Card>

      {quote.notes && (
        <Card>
          <CardHeader>
            <CardTitle>Internal notes</CardTitle>
          </CardHeader>
          <CardContent className="text-sm whitespace-pre-wrap">
            {quote.notes}
          </CardContent>
        </Card>
      )}

      {downloadError && (
        <div
          className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
          data-testid="download-error"
        >
          {downloadError}
        </div>
      )}

      <div className="flex justify-end gap-2">
        <Link href="/admin/quotes/new">
          <Button variant="outline">Create another quote</Button>
        </Link>
        <Button
          onClick={handleDownload}
          disabled={downloading}
          data-testid="download-pdf"
        >
          <Download className="h-4 w-4 mr-1.5" />
          {downloading ? 'Downloading…' : 'Download PDF'}
        </Button>
      </div>
    </div>
  );
}
