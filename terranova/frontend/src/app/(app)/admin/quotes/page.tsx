'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Download, FileSpreadsheet, Plus } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import {
  QuoteForbiddenError,
  type Quote,
  type QuoteStatus,
  useQuotesListQuery,
} from '@/hooks/use-quotes';
import { API_BASE_URL } from '@/lib/api';
import { useAppAuth } from '@/lib/auth';

const STATUS_OPTIONS: ReadonlyArray<{ value: '' | QuoteStatus; label: string }> = [
  { value: '', label: 'All statuses' },
  { value: 'draft', label: 'Draft' },
  { value: 'sent', label: 'Sent' },
  { value: 'accepted', label: 'Accepted' },
  { value: 'declined', label: 'Declined' },
  { value: 'expired', label: 'Expired' },
];

const STATUS_VARIANTS: Record<string, 'default' | 'secondary' | 'destructive' | 'outline'> = {
  draft: 'secondary',
  sent: 'default',
  accepted: 'default',
  declined: 'destructive',
  expired: 'outline',
};

function formatUsd(value: string): string {
  const n = parseFloat(value);
  if (Number.isNaN(n)) return '—';
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(n);
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-US', { dateStyle: 'medium' });
}

function isExpiringSoon(expiresAtIso: string): boolean {
  const now = Date.now();
  const expires = new Date(expiresAtIso).getTime();
  const sevenDays = 7 * 24 * 60 * 60 * 1000;
  return expires > now && expires - now <= sevenDays;
}

export default function QuotesListPage() {
  const router = useRouter();
  const [statusFilter, setStatusFilter] = useState<'' | QuoteStatus>('');
  const { data, isLoading, error } = useQuotesListQuery({
    status: statusFilter || null,
  });
  const { getToken } = useAppAuth();

  async function downloadPdf(quote: Quote) {
    const token = await getToken();
    const res = await fetch(`${API_BASE_URL}/api/v1/quotes/${quote.id}/pdf`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `quote-${new Date(quote.created_at).getFullYear()}-${String(quote.id).padStart(4, '0')}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  if (error instanceof QuoteForbiddenError) {
    return (
      <div className="container mx-auto max-w-5xl px-4 py-6 space-y-3" data-testid="quotes-forbidden">
        <h1 className="text-xl font-semibold">Admin access required</h1>
        <p className="text-sm text-muted-foreground">
          Quote management is restricted to admin users. Contact your inspection coordinator if you need access.
        </p>
      </div>
    );
  }

  return (
    <div className="container mx-auto max-w-5xl px-4 py-6 space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
            <FileSpreadsheet className="h-6 w-6 text-primary" />
            Quotes
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            {data ? `${data.total} total` : 'Loading…'}
          </p>
        </div>
        <Link href="/admin/quotes/new">
          <Button>
            <Plus className="h-4 w-4 mr-1.5" />
            New quote
          </Button>
        </Link>
      </header>

      <div className="flex items-center gap-2">
        <label htmlFor="status-filter" className="text-sm text-muted-foreground">
          Status:
        </label>
        <select
          id="status-filter"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as '' | QuoteStatus)}
          className="h-9 rounded-md border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          data-testid="status-filter"
        >
          {STATUS_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>{opt.label}</option>
          ))}
        </select>
      </div>

      {isLoading ? (
        <p className="text-sm text-muted-foreground" data-testid="quotes-loading">Loading quotes…</p>
      ) : error ? (
        <div className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm" data-testid="quotes-error">
          {process.env.NODE_ENV !== 'production'
            ? (error as Error).message
            : "We couldn't load quotes. Please try again, or contact support if this persists."}
        </div>
      ) : !data || data.items.length === 0 ? (
        <div className="rounded-md border p-6 text-center" data-testid="quotes-empty">
          <p className="text-sm text-muted-foreground">
            {statusFilter ? `No quotes with status "${statusFilter}".` : 'No quotes yet.'}
          </p>
          {!statusFilter && (
            <Link href="/admin/quotes/new" className="text-sm text-primary underline mt-2 inline-block">
              Create the first quote
            </Link>
          )}
        </div>
      ) : (
        <Table data-testid="quotes-table">
          <TableHeader>
            <TableRow>
              <TableHead>Customer</TableHead>
              <TableHead>Vertical</TableHead>
              <TableHead>Total</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Expires</TableHead>
              <TableHead>Created</TableHead>
              <TableHead className="text-right">PDF</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.items.map((quote) => (
              <TableRow
                key={quote.id}
                data-testid="quotes-row"
                className="cursor-pointer hover:bg-muted/40"
                onClick={() => router.push(`/admin/quotes/${quote.id}`)}
              >
                <TableCell className="font-medium">
                  {quote.customer_name}
                  {quote.customer_company && (
                    <span className="text-muted-foreground"> · {quote.customer_company}</span>
                  )}
                </TableCell>
                <TableCell className="capitalize">{quote.vertical}</TableCell>
                <TableCell>{formatUsd(quote.total_amount_usd)}</TableCell>
                <TableCell>
                  <Badge variant={STATUS_VARIANTS[quote.status] ?? 'secondary'}>
                    {quote.status}
                  </Badge>
                </TableCell>
                <TableCell>
                  {formatDate(quote.expires_at)}
                  {isExpiringSoon(quote.expires_at) && quote.status !== 'expired' && (
                    <Badge variant="outline" className="ml-2 border-amber-500 text-amber-600" data-testid="expiring-soon">
                      Soon
                    </Badge>
                  )}
                </TableCell>
                <TableCell>{formatDate(quote.created_at)}</TableCell>
                <TableCell className="text-right">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    aria-label="Download PDF"
                    data-testid="row-download-pdf"
                    onClick={(e) => {
                      e.stopPropagation();
                      downloadPdf(quote);
                    }}
                  >
                    <Download className="h-4 w-4" />
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}
