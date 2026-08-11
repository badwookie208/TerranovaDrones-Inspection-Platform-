'use client';

import { useState } from 'react';
import { ArrowDown, ArrowUp, ChevronsUpDown, Download } from 'lucide-react';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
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
import { type MyInvoice, useMyInvoicesQuery } from '@/hooks/use-my-invoices';
import { API_BASE_URL } from '@/lib/api';
import { useAppAuth } from '@/lib/auth';

const STATUS_VARIANT: Record<
  string,
  'default' | 'secondary' | 'destructive' | 'outline'
> = {
  draft: 'secondary',
  sent: 'default',
  paid: 'default',
  void: 'outline',
};

function money(v: string): string {
  const n = Number(v);
  return Number.isFinite(n)
    ? n.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
    : `$${v}`;
}

function fmtDate(s: string | null): string {
  if (!s) return '—';
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString('en-US');
}

type SortKey = 'amount' | 'due';
interface SortState {
  key: SortKey | null;
  dir: 'asc' | 'desc';
}

// "Unpaid" = issued and awaiting payment. Drafts aren't owed yet; void/paid done.
function isUnpaid(inv: MyInvoice): boolean {
  return inv.status === 'sent';
}

// Undated invoices sort last (treat null due date as +Infinity) so the sort is
// stable regardless of direction on the dated rows.
function dueTime(s: string | null): number {
  if (!s) return Number.POSITIVE_INFINITY;
  const t = new Date(s).getTime();
  return Number.isNaN(t) ? Number.POSITIVE_INFINITY : t;
}

function SortIcon({ active, dir }: { active: boolean; dir: 'asc' | 'desc' }) {
  if (!active) return <ChevronsUpDown className="h-3.5 w-3.5 opacity-50" />;
  return dir === 'asc' ? (
    <ArrowUp className="h-3.5 w-3.5" />
  ) : (
    <ArrowDown className="h-3.5 w-3.5" />
  );
}

export default function CustomerInvoicesPage() {
  const { data: invoices, isLoading, error } = useMyInvoicesQuery();
  const { getToken } = useAppAuth();
  const [unpaidOnly, setUnpaidOnly] = useState(false);
  const [sort, setSort] = useState<SortState>({ key: null, dir: 'asc' });

  const all = invoices ?? [];
  const filtered = unpaidOnly ? all.filter(isUnpaid) : all;
  const shown = sort.key
    ? [...filtered].sort((a, b) => {
        const cmp =
          sort.key === 'amount'
            ? Number(a.amount_total_usd) - Number(b.amount_total_usd)
            : dueTime(a.due_at) - dueTime(b.due_at);
        return sort.dir === 'asc' ? cmp : -cmp;
      })
    : filtered;

  function toggleSort(key: SortKey) {
    setSort((s) =>
      s.key === key
        ? { key, dir: s.dir === 'asc' ? 'desc' : 'asc' }
        : { key, dir: 'asc' },
    );
  }

  async function downloadPdf(inv: MyInvoice) {
    const token = await getToken();
    const res = await fetch(
      `${API_BASE_URL}/api/v1/invoices/mine/${inv.id}/pdf`,
      { headers: token ? { Authorization: `Bearer ${token}` } : {} },
    );
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${inv.number}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  return (
    <PageShell>
      <PageHeader
        title="Invoices"
        description="Invoices for your account. Your inspection team records payment as it's received."
      />

      <div className="mb-3 flex items-center gap-3" data-testid="invoices-toolbar">
        <Button
          size="sm"
          variant={unpaidOnly ? 'default' : 'outline'}
          aria-pressed={unpaidOnly}
          data-testid="invoices-unpaid-toggle"
          onClick={() => setUnpaidOnly((v) => !v)}
        >
          Unpaid only
        </Button>
        {unpaidOnly ? (
          <span className="text-xs text-muted-foreground">
            {shown.length} outstanding
          </span>
        ) : null}
      </div>

      <div className="rounded-md border border-border" data-testid="customer-invoices-page">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Invoice</TableHead>
              <TableHead>
                <button
                  type="button"
                  data-testid="invoices-sort-amount"
                  onClick={() => toggleSort('amount')}
                  className="inline-flex items-center gap-1 hover:text-foreground"
                >
                  Amount
                  <SortIcon active={sort.key === 'amount'} dir={sort.dir} />
                </button>
              </TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Issued</TableHead>
              <TableHead>
                <button
                  type="button"
                  data-testid="invoices-sort-due"
                  onClick={() => toggleSort('due')}
                  className="inline-flex items-center gap-1 hover:text-foreground"
                >
                  Due
                  <SortIcon active={sort.key === 'due'} dir={sort.dir} />
                </button>
              </TableHead>
              <TableHead>Paid</TableHead>
              <TableHead className="text-right">PDF</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading ? (
              <TableRow>
                <TableCell colSpan={7} className="text-sm text-muted-foreground">
                  Loading…
                </TableCell>
              </TableRow>
            ) : shown.length > 0 ? (
              shown.map((inv) => (
                <TableRow key={inv.id} data-testid={`invoice-row-${inv.id}`}>
                  <TableCell className="font-mono text-xs">{inv.number}</TableCell>
                  <TableCell>{money(inv.amount_total_usd)}</TableCell>
                  <TableCell>
                    <Badge variant={STATUS_VARIANT[inv.status] ?? 'secondary'}>
                      {inv.status}
                    </Badge>
                  </TableCell>
                  <TableCell>{fmtDate(inv.issued_at)}</TableCell>
                  <TableCell>{fmtDate(inv.due_at)}</TableCell>
                  <TableCell>{fmtDate(inv.paid_at)}</TableCell>
                  <TableCell className="text-right">
                    <Button
                      size="sm"
                      variant="outline"
                      data-testid={`invoice-pdf-${inv.id}`}
                      onClick={() => downloadPdf(inv)}
                    >
                      <Download className="h-4 w-4" />
                      PDF
                    </Button>
                  </TableCell>
                </TableRow>
              ))
            ) : (
              <TableRow>
                <TableCell
                  colSpan={7}
                  className="text-sm text-muted-foreground"
                  data-testid="invoices-empty"
                >
                  {/* 🔴 THIS TOLD CUSTOMERS THEY OWED NOTHING WHEN THE API
                      WAS DOWN. `error` was never destructured, so a 500, a
                      timeout or an expired token produced an empty list and
                      the reassuring "you're all paid up" line below. On a
                      money surface a false negative is worse than a broken
                      page. */}
                  {error
                    ? "Invoices couldn't be loaded — this does not mean you have none."
                    : unpaidOnly && all.length > 0
                      ? "No outstanding invoices — you're all paid up."
                      : 'No invoices yet.'}
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </div>
    </PageShell>
  );
}
